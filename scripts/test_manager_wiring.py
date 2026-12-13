"""Offline integration checks for Presales Workbench, using Python 3.10+.

Run with python3 -B scripts/test_manager_wiring.py.

Only fictional data is written to temporary folders. No server, worker thread,
model, connector, or native schedule is started. The reporting CLI runs locally.
"""

from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
import runpy
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

SOURCE = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SOURCE))
import workbench
import hourly_review
import manager_hourly


OWNER = "manager@example.test"
ZONE = "America/New_York"
WEEK_CLI = Path("scripts/workbench-hourly-week.py")
# A Friday at 09:03 in New York. Profile verification uses the current time.
AT = datetime(2026, 12, 11, 14, 3, tzinfo=timezone.utc)


class ManagerWiring(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="workbench-offline-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for path in ("workbench.py", "app/hourly_review.py", "examples/empty-state.json",
                     "profile.example.json", "VERSION", WEEK_CLI):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / path, target)

        observed = datetime.now(timezone.utc).isoformat()
        source = "https://app.slack.com/team/U0123456789"
        profile = {
            "identity": {"verified": True, "email": OWNER},
            "edition": {"verified": True, "email": OWNER, "edition": "manager",
                        "source_url": source, "observed_at": observed, "name": "Example Manager"},
            "schedules": {"light": {"enabled": True}, "timezone": ZONE,
                          "timezone_verified": True, "jobs": [],
                          "authorization": {"state": "chat_authorization_recorded"}},
            "read_requests": {"email": {"requested": True}, "slack": {"requested": False}},
        }
        roster = {"manager_email": OWNER, "verified": True, "observed_at": observed,
                  "source_url": source, "members": []}
        self.assertTrue(manager_hourly.enabled_profile(profile, OWNER), "Invalid manager fixture")
        self.profile = profile
        workbench.atomic_json(self.root / "workspace/profile.json", profile)
        workbench.atomic_json(self.root / "workspace/leadership/roster.json", roster)

        # Follow the real startup handoff, including Store's mode-dependent path.
        with (patch.object(workbench, "ROOT", self.root),
              patch.object(workbench, "verified_settings", return_value=None),
              patch.object(workbench, "Dispatcher"),
              patch.object(workbench, "ThreadingHTTPServer"),
              patch("local_checks.start_ic"),
              patch("local_checks.start_crm"),
              patch("deal_assignment_fast.Watcher.start"),
              patch.object(workbench.workbench_updates, "start_monitor", create=True),
              patch.object(workbench.adoption_reporting, "observe_start"),
              patch.object(workbench.codex_usage, "start_worker"),
              patch.object(workbench.usage_reporting, "start_worker"),
              patch.object(hourly_review.HourlyReview, "start", autospec=True) as start,
              patch.object(sys, "argv", ["workbench.py", "serve", "--mode", "personal"]),
              redirect_stdout(StringIO())):
            # Store's default root is bound when the module is imported.
            self.store = workbench.Store(self.root, "personal")
            with patch.object(workbench, "Store", return_value=self.store):
                workbench.main()
        start.assert_called_once()
        self.worker = start.call_args.args[0]

    def test_manager_opt_in_and_revocation_reach_the_worker(self):
        settings = self.worker.preference_source()
        self.assertTrue(settings["enabled"], "Verified manager opt-in did not reach the worker")
        self.assertEqual(settings["timezone"], ZONE)
        self.assertEqual(self.worker.authorized_sources(), {"gmail"})
        self.profile["schedules"]["light"]["enabled"] = False
        self.profile["read_requests"]["email"]["requested"] = False
        workbench.atomic_json(self.store.profile_path, self.profile)
        self.assertFalse(self.worker.preference_source()["enabled"])
        self.assertEqual(self.worker.authorized_sources(), set())

    def test_stale_personal_profile_cannot_restore_grants_or_bypass_native_jobs(self):
        workbench.atomic_json(self.store.folder / "profile.json", self.profile)
        for change in ({"recurring_requested": False},
                       {"authorization": {"state": "awaiting_chat_authorization"}},
                       {"previous_jobs": [{"kind": "light", "native_id": "old-job"}]}):
            with self.subTest(change=change):
                current = {**self.profile, "schedules": {**self.profile["schedules"], **change}}
                workbench.atomic_json(self.store.profile_path, current)
                self.assertFalse(self.worker.preference_source()["enabled"])
                self.assertEqual(self.worker.authorized_sources(), set())
        self.store.profile_path.unlink()
        self.assertFalse(self.worker.preference_source()["enabled"])

    def test_later_cadence_edits_keep_previous_native_light_guard(self):
        settings = self.profile["schedules"]
        settings.update(recurring_requested=True,
                        previous_jobs=[{"native_id": "legacy", "kind": "light"}],
                        jobs=[{"native_id": "daily", "kind": "daily"}])
        current = self.profile
        for hour in ["18:00", "19:00"]:
            current = workbench.onboarding.update(current, {"action": "cadence_preferences", "daily_time": hour})
            workbench.atomic_json(self.store.profile_path, current)
            self.assertFalse(self.worker.preference_source()["enabled"])
            self.assertEqual(self.worker.authorized_sources(), set())
            self.assertEqual([r["native_id"] for r in current["schedules"]["previous_jobs"]], ["legacy", "daily"])

    def test_one_off_then_new_request_does_not_reactivate_recurring_grant(self):
        stamp = datetime.now(timezone.utc)
        past = (stamp - timedelta(days=1)).isoformat()
        self.profile["schedules"]["authorization"].update(reference="earlier grant", authorized_at=past)
        current = self.profile
        for requested in [False, True]:
            current = workbench.onboarding.update(current, {"action": "orientation_request",
                                                  "sources": ["calendar"], "recurring_requested": requested})
            current["onboarding"]["first_run"] = {"authorization_reference": "one-off only",
                                                    "coverage": [{"source": "calendar", "status": "complete"}]}
            workbench.atomic_json(self.store.profile_path, current)
            self.assertFalse(self.worker.preference_source()["enabled"])
            self.assertFalse(manager_hourly.source_enabled(current, "calendar"))
        self.assertEqual(current["schedules"]["authorization_history"], [self.profile["schedules"]["authorization"]])
        receipt = self.schedule_receipt(past)
        with self.assertRaisesRegex(ValueError, "predates the opt-out"):
            workbench.orientation.record_schedule(current, receipt, datetime.now(timezone.utc).isoformat())
        fresh = datetime.now(timezone.utc).isoformat()
        renewed = workbench.orientation.record_schedule(current, self.schedule_receipt(fresh), fresh)
        self.assertTrue(manager_hourly.enabled_profile(renewed, OWNER))
        self.assertTrue(manager_hourly.source_enabled(renewed, "calendar"))

    @staticmethod
    def schedule_receipt(at):
        rule = "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;BYHOUR=17;BYMINUTE=30"
        return {"schema_version": 1, "authorization_reference": "fictional recurring grant", "authorized_at": at,
                "timezone": ZONE, "timezone_evidence": {"source_url": "https://calendar.google.com/settings",
                    "quote": "Fictional time zone", "observed_at": at},
                "jobs": [{"kind": "daily", "native_id": "fixture-daily", "provider": "codex", "rrule": rule,
                          "readback": {"native_id": "fixture-daily", "rrule": rule, "timezone": ZONE,
                                       "status": "ACTIVE", "checked_at": at, "reference": "fixture"}}]}

    def test_new_source_coverage_does_not_expand_an_earlier_recurring_grant(self):
        stamp = datetime.now(timezone.utc)
        past = (stamp - timedelta(days=1)).isoformat()
        self.profile["schedules"]["authorization"]["authorized_at"] = past
        current = workbench.onboarding.update(self.profile, {"action": "orientation_request",
                                              "sources": ["email", "calendar"], "recurring_requested": True})
        current["onboarding"]["first_run"] = {"authorization_reference": "one-off audit",
            "coverage": [{"source": key, "status": "complete"} for key in ("calendar", "email")]}
        self.assertFalse(manager_hourly.source_enabled(current, "calendar"))
        receipt = self.schedule_receipt(past)
        unchanged = workbench.orientation.record_schedule(current, receipt, stamp.isoformat())
        self.assertFalse(manager_hourly.source_enabled(unchanged, "calendar"))
        fresh = datetime.now(timezone.utc).isoformat()
        grant = {**self.schedule_receipt(fresh), "recurring_sources": ["email"]}
        renewed = workbench.orientation.record_schedule(current, grant, fresh)
        self.assertTrue(manager_hourly.source_enabled(renewed, "email"))
        self.assertFalse(manager_hourly.source_enabled(renewed, "calendar"))
        pending = workbench.orientation.schedule_status(renewed)["light"]["sources_pending_approval"]
        self.assertEqual(pending, ["calendar"])
        renewed["read_requests"]["email"]["requested_at"] = (stamp + timedelta(minutes=1)).isoformat()
        self.assertFalse(manager_hourly.source_enabled(renewed, "email"))
        replayed = workbench.orientation.record_schedule(renewed, self.schedule_receipt(fresh), fresh)
        self.assertFalse(manager_hourly.source_enabled(replayed, "calendar"))
        self.assertFalse(manager_hourly.source_enabled(replayed, "email"))
        renewed["schedules"]["authorization"]["owner"] = "former@example.test"
        self.assertFalse(manager_hourly.enabled_profile(renewed, OWNER))
        with self.assertRaisesRegex(ValueError, "selected sources"):
            workbench.orientation.record_schedule(current, {**grant, "recurring_sources": ["slack"]}, fresh)

    def test_previous_opt_out_stays_revoked_on_upgrade_until_reauthorized(self):
        self.profile["schedules"]["recurring_requested"] = False
        renewed = workbench.onboarding.update(self.profile, {"action":"cadence_preferences", "recurring_requested":True})
        self.assertFalse(manager_hourly.enabled_profile(renewed, OWNER))
        self.assertEqual(renewed["schedules"]["authorization_history"], [self.profile["schedules"]["authorization"]])

    def test_existing_approved_source_keeps_working_across_schedule_refresh(self):
        stamp = datetime.now(timezone.utc)
        self.profile["schedules"].update(recurring_requested=True)
        self.profile["schedules"]["authorization"]["authorized_at"] = stamp.isoformat()
        self.profile["read_requests"]["email"].update(requested_at=(stamp-timedelta(days=2)).isoformat(),
                                                      status="awaiting_chat_approval")
        self.profile["onboarding"] = {"first_run": {"authorization_reference":"original",
                                      "coverage":[{"source":"email","status":"complete"}]}}
        refreshed = workbench.orientation.record_schedule(self.profile, self.schedule_receipt(stamp.isoformat()),
                                                           stamp.isoformat())
        for profile in (self.profile, refreshed):
            workbench.atomic_json(self.store.profile_path, profile)
            self.assertTrue(self.worker.preference_source()["enabled"])
            self.assertEqual(self.worker.authorized_sources(), {"gmail"})
            self.assertNotIn("sources_pending_approval", workbench.orientation.schedule_status(profile)["light"])

    def test_unverified_capture_preference_does_not_open_wispr(self):
        client = MagicMock()
        client.tool.return_value = {"structuredContent": {"email": OWNER}}
        client.call.return_value = {"structuredContent": {"events": []}}
        self.profile["read_requests"].update(calendar={"requested": True}, meeting_notes={"requested": True})
        self.profile["preferences"] = {"call_capture": {"provider": "Wispr Flow", "state": "not_verified"}}
        workbench.atomic_json(self.store.profile_path, self.profile)
        with patch.object(manager_hourly, "wispr_candidates", return_value=[]) as candidates:
            result = self.worker.manager_lane(self.worker, client, "fixture", "run", AT, True)
            self.assertEqual(result["state"], "pending")
            candidates.assert_not_called()
            self.profile["preferences"]["call_capture"]["state"] = "verified"
            workbench.atomic_json(self.store.profile_path, self.profile)
            result = self.worker.manager_lane(self.worker, client, "fixture", "run", AT, True)
            self.assertEqual(result["state"], "checked")
            candidates.assert_called_once()

    def test_new_requests_wait_for_evidence_and_feature_opt_out_wins(self):
        self.profile["read_requests"]["email"]["status"] = "awaiting_chat_approval"
        workbench.atomic_json(self.store.profile_path, self.profile)
        self.assertEqual(self.worker.authorized_sources(), set())
        self.profile["onboarding"] = {"first_run": {"authorization_reference": "fixture",
                                      "coverage": [{"source": "email", "status": "complete"}]}}
        workbench.atomic_json(self.store.profile_path, self.profile)
        self.assertEqual(self.worker.authorized_sources(), {"gmail"})
        self.profile["preferences"] = {"automatic_features": {
            "features": {"email_action_capture": False, "weekly_qci_reviews": False}}}
        workbench.atomic_json(self.store.profile_path, self.profile)
        self.assertEqual(self.worker.authorized_sources(), set())
        self.assertFalse(self.worker.preference_source()["weekly_qci_reviews"])

    def test_calendar_probe_reads_only_the_verified_profile_and_honors_revocation(self):
        client = MagicMock()
        client.tool.return_value = {"structuredContent": {"email": OWNER}}
        client.call.return_value = {"structuredContent": {"events": []}}
        self.profile["read_requests"]["calendar"] = {"requested": True}
        workbench.atomic_json(self.store.profile_path, self.profile)
        result = self.worker.manager_lane(self.worker, client, "fixture", "run", AT, True)
        self.assertEqual(result["calendar_events"], 0)
        self.assertEqual(result["state"], "pending", "No transcript coverage was configured")
        self.assertEqual(client.call.call_args.args[1]["arguments"]["timezone_str"], ZONE)
        self.profile["read_requests"]["calendar"]["requested"] = False
        workbench.atomic_json(self.store.profile_path, self.profile)
        client.reset_mock()
        self.assertEqual(self.worker.manager_lane(self.worker, client, "fixture", "run", AT, True)["state"],
                         "disabled")
        client.tool.assert_not_called()
        client.call.assert_not_called()

    def test_paginated_calendar_updates_manager_and_personal_occurrences(self):
        client = MagicMock()
        client.tool.return_value = {"structuredContent": {"email": OWNER}}
        client.call.side_effect = [
            {"structuredContent": {"events": [], "next_page_token": "two"}},
            {"structuredContent": {"events": [{"id":"M", "status":"cancelled"}]}}]
        self.profile["read_requests"]["calendar"] = {"requested": True}
        workbench.atomic_json(self.store.profile_path,self.profile)
        result=self.worker.manager_lane(self.worker,client,"fixture","run",AT,False)
        self.assertTrue(result["identity_verified"])
        self.assertEqual(client.call.call_args.args[1]["arguments"]["next_page_token"],"two")
        for folder in (self.root/"workspace/leadership", self.store.folder):
            saved=json.loads((folder/"hourly-calendar-occurrences.json").read_text())
            self.assertEqual(saved["M"]["status"],"cancelled")

    def test_qci_opt_out_omits_the_prompt_and_skips_staging(self):
        self.profile["preferences"] = {"modules": {"weekly_qci": False}}
        workbench.atomic_json(self.store.profile_path, self.profile)
        self.worker.runner = MagicMock()
        client = self.worker.runner.return_value.__enter__.return_value
        client.tool.return_value = {"structuredContent": {"email": OWNER}}
        client.call.return_value = {"structuredContent": {"message_ids": ["fixture"]}}
        client.turn.return_value = "completed"
        day = AT.date().isoformat()
        receipt = self.store.folder / "daytime-reviews" / day / "0903.json"
        workbench.atomic_json(receipt, {"run_id": "fixture"})
        with (patch.object(hourly_review, "cli_binary", return_value="fixture"),
              patch.object(hourly_review.hourly_qci, "stage") as stage):
            result = self.worker.run("fixture", AT - timedelta(minutes=75), AT)
        self.assertFalse(result["review_receipt_verified"], "Bare run ID cannot satisfy a new attempt")
        self.assertEqual(result["state"], "partial")
        # The uncertain message stays with daily reconciliation. Never launch it twice.
        with patch.object(hourly_review, "cli_binary", return_value="fixture"):
            repeat = self.worker.run("fixture", AT - timedelta(minutes=75), AT)
        self.assertFalse(repeat["model_started"])
        client.call.return_value = {"structuredContent": {"message_ids": ["next"]}}
        later = AT + timedelta(hours=1)
        contract = hourly_review.proof.contract(OWNER, "manager", AT, later)
        receipt = receipt.with_name(f"1003-{contract['attempt']}.json")
        workbench.atomic_json(receipt, {**contract,"run_id":"fixture","status":"completed",
            "verified_readback":True,"changed_task_ids":[],"remaining_gaps":[],
            "gmail_verification":[{"id":"next","decision":"no_action","exact_review":True}]})
        with (patch.object(hourly_review, "cli_binary", return_value="fixture"),
              patch.object(hourly_review.proof, "contract", return_value=contract),
              patch.object(hourly_review.hourly_qci, "stage") as stage):
            result = self.worker.run("fixture", AT, later)
        self.assertTrue(result["review_receipt_verified"])
        self.assertNotIn(hourly_review.hourly_qci.INSTRUCTION, client.turn.call_args.args[1])
        stage.assert_not_called()

    def weekly_summary(self):
        day = AT.date().isoformat()
        cli = self.root / WEEK_CLI
        output = StringIO()
        with (patch.object(sys, "argv", [str(cli), "--from", day, "--through", day]),
              redirect_stdout(output)):
            runpy.run_path(str(cli), run_name="__main__")
        return json.loads(output.getvalue())

    def test_weekly_cli_reads_one_real_slot_from_a_stubbed_review(self):
        # Let tick() resolve the real settings and write its own receipt.
        self.worker.clock = lambda: AT
        fake_review = {"state": "checked", "manager_one_on_ones": {"state": "checked", "filed": 1}}
        with (patch.object(hourly_review, "active_daily", return_value=None),
              patch.object(self.worker, "run", return_value=fake_review) as run):
            self.assertTrue(self.worker.tick()["finished_at"])
            self.assertIsNone(self.worker.tick(), "A repeated tick duplicated the same hourly slot")
            run.assert_called_once()

        day = AT.date().isoformat()
        summary = self.weekly_summary()
        self.assertEqual(summary["expected_hourly_slots"], len(manager_hourly.TIMES))
        self.assertEqual(summary["finished_hourly_slots"], 1, "The CLI missed the worker's receipt")
        self.assertEqual(len(summary["missing_hourly_slots"]), len(manager_hourly.TIMES) - 1)
        self.assertNotIn(f"{day} 09:00", summary["missing_hourly_slots"])
        self.assertEqual(summary["manager_one_on_ones"]["outcomes"]["filed"], 1)

    def test_legacy_receipt_fills_only_an_absent_slot(self):
        relative = Path("hourly-comms") / AT.date().isoformat()
        old = self.store.folder.parent / relative
        current = self.store.folder / relative
        complete = {"finished_at": AT.isoformat(), "state": "processed", "model_started": True,
                    "reported_cost_usd": 1}
        for hour in ("0900", "1000", "1100"):
            workbench.atomic_json(old / (hour + ".json"), complete)
        workbench.atomic_json(current / "0900.json", {**complete, "state": "partial", "reported_cost_usd": 2})
        workbench.atomic_json(current / "1000.json", {"state": "running"})
        workbench.atomic_json(self.root / "workspace/demo" / relative / "1200.json", complete)
        summary = self.weekly_summary()
        self.assertEqual(summary["finished_hourly_slots"], 2)
        self.assertEqual(summary["hourly_communications"]["observed_usd"], 3)
        self.assertEqual(summary["hourly_coverage_gaps"], ["2026-12-11 09:00"])
        self.assertIn("2026-12-11 10:00", summary["missing_hourly_slots"])

    def test_daily_usage_matches_local_date_and_deduplicates_upgrades(self):
        self.profile["schedules"]["timezone"] = "America/Los_Angeles"
        workbench.atomic_json(self.store.profile_path, self.profile)
        for folder, amount in ((self.store.folder.parent, 3), (self.store.folder, 5)):
            db = sqlite3.connect(folder / "codex-usage.sqlite3")
            try:
                db.executescript("""
                    CREATE TABLE daily_runs(run_id,start_at,state);
                    CREATE TABLE daily_native_deltas(run_id,field,value);
                    CREATE TABLE daily_tokens(run_id,total_tokens);
                    INSERT INTO daily_runs VALUES('fixture','2026-12-12T07:00:00Z','completed');
                """)
                db.execute("INSERT INTO daily_native_deltas VALUES('fixture','native_usd_micros',?)",
                           (amount * 1_000_000,))
                db.commit()
            finally:
                db.close()
        runs = self.weekly_summary()["daily_runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["observed_usd"], 5)
        self.assertEqual(runs[0]["date"], "2026-12-11")


class SkillParity(unittest.TestCase):
    def test_workflow_bodies_match_across_assistants(self):
        def bodies(directory):
            result = {}
            for path in (SOURCE / directory / "skills").glob("*/SKILL.md"):
                content = path.read_text(encoding="utf-8")
                if content.startswith("---\n"):
                    # Each assistant can use its own discovery metadata.
                    content = content.split("\n---\n", 1)[1]
                result[path.parent.name] = content.strip()
            return result

        codex, claude = bodies(".agents"), bodies(".claude")
        self.assertTrue(codex, "No bundled skills found")
        self.assertEqual(codex.keys(), claude.keys())
        for name in sorted(codex):
            with self.subTest(skill=name):
                self.assertEqual(codex[name], claude[name], f"Workflow guidance differs for {name}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

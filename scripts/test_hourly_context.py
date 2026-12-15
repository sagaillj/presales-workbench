"""Offline round trips and model-call boundaries for the hourly communications packet."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import hourly_review as hourly

OWNER = "operator@example.test"
SLACK_ID = "U123ABC456"
START = datetime(2026, 12, 11, 13, 45, 5, tzinfo=timezone.utc)
END = START + timedelta(minutes=75)
RUN = "hourly-comms-2026-12-11-1000-0500"
RECEIPT = "workspace/personal/daytime-reviews/2026-12-11/1000.json"
WINDOWS = {"direct_and_group_dms": "checked", "verified_user_tag": "checked",
           "mapped_deal_channels": "bounded"}


def fixture(size):
    texts = ('Can you verify “Q4” and send the résumé before 3? 👋',
             'Attendez le retour du client.\nÉchéance : vendredi.',
             'The quote says "A, B" — keep \\ and [1,2] exactly as shown.',
             '受け取りました。No action needed…')
    rows = []
    for i in range(size):
        at = END - timedelta(seconds=90 * (i + 1), microseconds=12345 * (i + 1))
        channel = ("D" if i % 2 else "C") + "0FIZZY012" + str(i % 6)
        stamp = f"{at.timestamp():.6f}"
        url = f"https://example.slack.com/archives/{channel}/p{stamp.replace('.', '')}"
        rows.append({"key": channel + ":" + stamp, "direct": bool(i % 2), "at": at.isoformat(),
                     "author_id": "U01WTX34Y" + str(i % 12), "source_url": url,
                     "text": texts[i % len(texts)], "clipped": i % 4 == 3})
    return {"slack": rows, "gmail": ["1234feedab5678ef"]}


def render(samples, formatter=hourly.prompt):
    return formatter(RUN, START, END, {"slack": "changed" if samples["slack"] else "no_new_matches",
                                       "gmail": "changed"}, samples, RECEIPT, qci=True, manager=True,
                     slack_windows=WINDOWS)


def unpack(prompt):
    raw = prompt.split("<untrusted_connector_probe>\n", 1)[1].rsplit("\n</untrusted_connector_probe>", 1)[0]
    packet = json.loads(raw)
    slack = packet["slack"]
    if isinstance(slack, dict):
        packet["slack"] = [dict(zip(slack["columns"], row, strict=True)) for row in slack["rows"]]
    return packet


class HourlyContext(unittest.TestCase):
    def test_prompt_round_trip_preserves_order_text_keys_and_coverage(self):
        for size in (0, 1, 12, 36):
            with self.subTest(size=size):
                samples = fixture(size)
                expected = deepcopy(samples)
                prompt = render(samples)
                self.assertEqual(samples, expected)
                self.assertEqual(unpack(prompt), expected)
                self.assertEqual("slack.columns" in prompt, size > 1)
                self.assertIn(str(WINDOWS), prompt)
                self.assertIn("automations/daytime-check.md", prompt)
                self.assertIn("slack_verification", prompt)
                self.assertIn(hourly.hourly_qci.INSTRUCTION, prompt)
                self.assertIn("preserve Slack unread state", prompt)

    def test_extra_fields_survive_reordered_and_mixed_records(self):
        packet = fixture(3)
        packet["slack"][1] = dict(reversed(list(packet["slack"][1].items())))
        self.assertEqual(unpack(render(packet)), packet)
        packet["slack"][2]["metadata"] = {"arbitrary": [None, True, "extra"]}
        self.assertEqual(unpack(render(packet)), packet)
        self.assertNotIn("slack.columns", render(packet))


class ScreeningContext(unittest.TestCase):
    def test_compact_screen_keeps_exact_values_and_requires_complete_routes(self):
        import slack_fast
        packet = fixture(12)['slack']
        with tempfile.TemporaryDirectory() as temp:
            factory = MagicMock()
            server = factory.return_value.__enter__.return_value
            server.call.return_value = {"thread": {"id": "test"}, "model": slack_fast.MODEL}
            captured = []
            def turn(thread, prompt, **kwargs):
                captured.append(prompt)
                kwargs['collect']({"type": "agentMessage", "text": json.dumps({"items": [
                    {"id": row['key'], "route": "review"} for row in packet[:-1]]})})
                return 'completed'
            server.turn.side_effect = turn
            routes, _, _ = slack_fast.screen(Path(temp), SLACK_ID, packet, client_class=factory)
        self.assertEqual(routes, {})
        payload = captured[0].split('\n', 1)[1]
        fields = ('key', 'direct', 'author_id', 'text')
        expected = [{key: row[key] for key in fields} for row in packet]
        self.assertEqual(json.loads(payload), expected)
        self.assertLess(len(payload), len(json.dumps(expected, ensure_ascii=False)))


class HourlyProbe(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.allowed = {"slack"}
        self.runner = MagicMock()
        self.client = self.runner.return_value.__enter__.return_value
        self.client.tool.return_value = {"structuredContent": {
            "result": f"Email: {OWNER.upper()}\nUser ID: {SLACK_ID}"}}
        self.client.call.return_value = {"structuredContent": {
            "results": "\nNo results found.\n", "pagination_info": "End of results"}}
        self.worker = hourly.HourlyReview(
            self.root, self.root / "workspace/personal", OWNER, runner=self.runner,
            authorized_sources=lambda: self.allowed)
        self.client.start_thread.return_value = "fixture-thread"

    def review(self, **options):
        with patch.object(hourly, "cli_binary", return_value="fixture"):
            return self.worker.run(RUN, START, END, **options)

    def test_authorized_empty_probe_reads_profile_once_and_skips_turn(self):
        result = self.review()
        self.client.tool.assert_called_once_with(
            "fixture-thread", "slack.slack_read_user_profile", {"response_format": "detailed"})
        requests = [call.args[1]["arguments"] for call in self.client.call.call_args_list]
        self.assertEqual([args["channel_types"] for args in requests],
                         ["im", "mpim", "public_channel,private_channel"])
        self.assertIn(SLACK_ID, self.client.call.call_args.args[1]["arguments"]["filters"])
        self.assertEqual(result["sources"], {"gmail": "disabled", "slack": "no_new_matches"})
        self.assertEqual(result["state"], "probe_complete")
        self.assertFalse(result["model_started"])
        self.client.turn.assert_not_called()

    def test_no_slack_scope_skips_identity_search_and_model(self):
        self.allowed.clear()
        result = self.review()
        self.assertEqual(result["sources"]["slack"], "disabled")
        self.client.tool.assert_not_called()
        self.client.call.assert_not_called()
        self.client.turn.assert_not_called()

    def test_unverified_or_conflicting_identity_reports_partial_without_search(self):
        for data in ({"email": OWNER}, {"result": "User ID: U234"},
                     {"result": "Email: other@example.test\nUser ID: U234"},
                     {"result": f"Email: {OWNER}\nUser ID: C234"},
                     {"result": f"Email: {OWNER}\nUser ID: U234\nUser ID: W456"},
                     {"email": OWNER, "result": "Email: other@example.test\nUser ID: U234"}):
            with self.subTest(data=data):
                self.client.tool.return_value = {"structuredContent": data}
                result = self.review()
                self.assertEqual(result["state"], "partial")
                self.assertEqual(result["sources"]["slack"], "unavailable")
                self.client.call.assert_not_called()
                self.client.turn.assert_not_called()

    def test_changed_rows_keep_verified_keys_and_one_model_turn(self):
        rows = [{**row, "version": str(i)} for i, row in enumerate(fixture(12)["slack"])]
        def respond(thread, prompt, **kwargs):
            path = prompt.split("JSON receipt at ",1)[1].split(" with run_id=",1)[0]
            contract = json.JSONDecoder().raw_decode(prompt.split("fields into your receipt: ",1)[1])[0]
            hourly.save(path, {**contract, "run_id":RUN, "verified_readback":True, "status":"partial",
                         "remaining_gaps":["pending"],"changed_task_ids":[], "slack_verification":[
                             {"id":row["key"],"decision":"pending"} for row in rows]})
            return "completed"
        self.client.turn.side_effect = respond
        with patch("slack_fast.discover", return_value=(rows, WINDOWS)):
            result = self.review()
        self.client.tool.assert_called_once()
        self.client.turn.assert_called_once()
        packet = unpack(self.client.turn.call_args.args[1])
        self.assertCountEqual([row["key"] for row in packet["slack"]], [row["key"] for row in rows])
        self.assertEqual(result["luna_comparison"]["pending"], len(rows))
        self.assertEqual(result["slack_windows"], WINDOWS)
        self.assertTrue(result["review_receipt_verified"])
        self.assertEqual(result["state"], "partial")

    def test_changed_probe_obeys_probe_only_and_cost_limits(self):
        with patch("slack_fast.discover", return_value=(fixture(1)["slack"], WINDOWS)):
            for options in ({"probe_only": True}, {"communications_at_limit": True}):
                result = self.review(**options)
                self.assertEqual(result["sources"]["slack"], "changed")
                self.assertFalse(result["model_started"])
        self.client.turn.assert_not_called()


if __name__ == "__main__":
    unittest.main()

"""Offline checks for the bundled daily entry points, without reading a workspace."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = "skills/presales-daily-closeout/SKILL.md"
ENTRY = ("AGENTS.md", "automations/daily-closeout.md", ".agents/" + SKILL, ".claude/" + SKILL)


class ReviewRouting(unittest.TestCase):
    def test_all_bundled_procedure_and_command_references_resolve(self):
        pattern = r"(?<![\w/.-])(?:\.\./)*(?:(?:docs|scripts|automations|app)/[\w.-]+\.(?:md|py)|AGENTS\.md|USAGE-TERMS\.md|workbench\.py)\b"
        for entry in (*ENTRY, "automations/daytime-check.md", "automations/do-for-me.md", "CLAUDE.md"):
            file = ROOT / entry
            for reference in re.findall(pattern, file.read_text(encoding="utf-8")):
                with self.subTest(entry=entry, reference=reference):
                    base = file.parent if reference.startswith("../") else ROOT
                    self.assertTrue((base / reference).is_file())

    def test_shared_skill_preserves_daily_and_hygiene_routes(self):
        codex, claude = [(ROOT / path).read_bytes() for path in ENTRY[2:]]
        self.assertEqual(codex, claude)
        for path in ("automations/daily-closeout.md", "docs/DAILY-CLOSEOUT.md",
                     "docs/DATA-CONTRACT.md", "docs/CALL-HYGIENE.md"):
            self.assertIn(path, codex.decode())

    def test_light_workflow_has_scoped_reads_and_retains_approval_gates(self):
        prompt = (ROOT / "automations/daytime-check.md").read_text().split("## Prompt", 1)[1]
        for guard in ("schedules.light.enabled", "recurring source scope",
                      "docs/ONBOARDING.md only", "docs/DAILY-CLOSEOUT.md only",
                      "docs/SLACK-UNREAD-PRESERVATION.md", "docs/SLACK-READ-PLAN.md",
                      "original unread boundaries", "replies to older roots",
                      "docs/ACTION-CARDS.md", "direct sender", "Never retry an uncertain",
                      "review_execution", "review_recovery", "specific current-user authorization"):
            self.assertIn(guard, prompt)
        self.assertNotIn("daily-start --run", prompt)

    def test_native_prompt_includes_usage_lifecycle_and_resume_guards(self):
        text = (ROOT / ENTRY[1]).read_text(encoding="utf-8").split("## Prompt", 1)[1]
        commands = ["daily-start --run RUN_ID", "daily-heartbeat --run RUN_ID",
                    "daily-finish --run RUN_ID --state", "usage-send"]
        positions = [text.index("python3 scripts/workbench_ops.py " + command) for command in commands]
        self.assertEqual(positions, sorted(positions))
        for item in ("review_context.py --run RUN_ID", "read-only", "body-free",
                     "review_execution", "review_recovery", "feature-status", "feature-record",
                     "docs/FEATURE-EXECUTION.md", "docs/MANAGER-REVIEW.md", "docs/DAILY-RECAP-EVIDENCE.md"):
            self.assertIn(item, text)


if __name__ == "__main__":
    unittest.main()

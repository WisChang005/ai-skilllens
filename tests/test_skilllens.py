import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from skilllens.cli import main
from skilllens.scanner import scan, summaries, unused_summaries


class SkillLensTest(unittest.TestCase):
    def test_inventory_profiles_duplicates_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            self._skill(home / ".codex" / "skills" / "review", "Review", "1.0")
            self._skill(home / ".codex-company" / "skills" / "review", "Review", "2.0")
            self._skill(home / ".claude" / "custom-skills" / "docs", "Docs", "1.0")
            (home / ".codex" / "history.jsonl").write_text(
                json.dumps({"session_id": "s1", "ts": 1700000000, "text": "/review"}) + "\nmalformed\n",
                encoding="utf-8",
            )
            (home / ".codex-company" / "history.jsonl").write_text(
                json.dumps({"session_id": "s2", "ts": 1700000100, "type": "skill_invocation", "skill": "Review"}) + "\n",
                encoding="utf-8",
            )

            result = scan(home=home)
            self.assertEqual({item.profile for item in result.profiles}, {"default", "company"})
            self.assertEqual(len(result.installations), 3)
            review = next(item for item in summaries(result) if item.skill_name == "Review")
            self.assertEqual(review.observed_calls, 2)
            self.assertEqual(review.confidence, "HIGH")
            self.assertEqual(len(review.duplicate_locations), 2)
            self.assertEqual(len(result.usage), 2)
            self.assertEqual(len(result.warnings), 1)
            stale = unused_summaries(result, 30, datetime(2024, 1, 1, tzinfo=timezone.utc))
            self.assertEqual(next(item for item in stale if item.skill_name == "Review").status, "Not observed in last 30 days")

            with patch("sys.stdout") as stdout:
                self.assertEqual(main(["scan", "--json", "--redact-paths", "--home", str(home)]), 0)
                payload = json.loads("".join(call.args[0] for call in stdout.write.call_args_list))
            self.assertEqual(len(payload["installations"]), 3)
            self.assertTrue(all(item["path"].startswith("~/") for item in payload["installations"]))
            self.assertEqual(payload["usage"][0]["source"], "~/.codex/history.jsonl")

    @staticmethod
    def _skill(path: Path, name: str, version: str) -> None:
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(
            f"---\nname: {name}\nversion: {version}\ndescription: test\n---\n\n# Private body\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    unittest.main()

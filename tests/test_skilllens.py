import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from skilllens.cli import main
from skilllens.models import ScanResult, SkillInstallation
from skilllens.report import _display_warning, result_dict, terminal, write_csv
from skilllens.scanner import duplicate_groups, installation_summaries, scan, shared_groups, summaries, unused_summaries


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
            console = terminal(result, redact_paths=True, home=home)
            self.assertIn("SkillLens · local scan", console)
            self.assertIn("📊 SUMMARY", console)
            self.assertIn("🏆 TOP OBSERVED SKILLS", console)
            self.assertIn("PROFILE", console)
            self.assertIn("Installed records", console)
            self.assertIn("Unique skills", console)
            self.assertNotIn("\033[", console)
            self.assertIn("\033[", terminal(result, redact_paths=True, home=home, color=True))

    def test_empty_profile_csv_and_warning_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            (home / ".codex").mkdir()
            result = scan(home=home)
            payload = result_dict(
                ScanResult(
                    profiles=result.profiles,
                    warnings=[f"inaccessible {home}/private.txt", "inaccessible /outside/private.txt"],
                ),
                redact_paths=True,
                home=home,
            )
            self.assertEqual(payload["profile_comparison"][0]["installed_skills"], 0)
            rendered = json.dumps(payload)
            self.assertNotIn(str(home), rendered)
            self.assertNotIn("/outside/private.txt", rendered)
            self.assertIn("<redacted>", rendered)

            skill = home / ".codex" / "skills" / "one"
            self._skill(skill, "One", "1.0")
            result = scan(home=home)
            csv_path = home / "report.csv"
            write_csv(result, csv_path, redact_paths=True, home=home)
            csv_text = csv_path.read_text(encoding="utf-8")
            self.assertIn("skill_name,agent,profile", csv_text)
            self.assertNotIn(str(home), csv_text)

    def test_duplicate_group_kinds_and_missing_skill(self) -> None:
        result = ScanResult(installations=[
            SkillInstallation("Review", "/a/review", "codex", "default", content_hash="hash-a"),
            SkillInstallation("Review", "/b/review", "codex", "company", content_hash="hash-b"),
            SkillInstallation("Alpha", "/c/alpha", "claude", "default", content_hash="hash-c"),
            SkillInstallation("Beta", "/d/beta", "claude", "default", content_hash="hash-c"),
            SkillInstallation("review-tool", "/e/review-tool", "claude", "default", content_hash="hash-d"),
            SkillInstallation("review_tool", "/f/review_tool", "claude", "default", content_hash="hash-e"),
        ])
        self.assertEqual({item["kind"] for item in duplicate_groups(result)}, {"same-name", "same-content", "similar-name"})

        with tempfile.TemporaryDirectory() as temporary:
            stderr = StringIO()
            with redirect_stderr(stderr):
                code = main(["skill", "nonexistent", "--home", temporary])
            self.assertEqual(code, 1)
            self.assertIn("Skill not found: nonexistent", stderr.getvalue())

    def test_symlinked_skill_roots_are_shared_not_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            shared_root = home / "shared-skills"
            self._skill(shared_root / "review", "Review", "1.0")
            (home / ".codex").mkdir()
            (home / ".claude").mkdir()
            try:
                (home / ".codex" / "skills").symlink_to(shared_root, target_is_directory=True)
                (home / ".claude" / "skills").symlink_to(shared_root, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"symlink unavailable: {error}")

            result = scan(home=home)
            self.assertEqual(len(result.installations), 2)
            self.assertEqual(duplicate_groups(result), [])
            self.assertEqual(len(shared_groups(result)), 1)
            self.assertEqual(shared_groups(result)[0]["kind"], "shared-location")
            payload = result_dict(result, redact_paths=True, home=home)
            self.assertNotIn(str(home), json.dumps(payload["shared"]))

            (home / ".claude" / "history.jsonl").write_text(
                json.dumps({"timestamp": "2026-01-01T00:00:00Z", "display": "/review"}) + "\n",
                encoding="utf-8",
            )
            result = scan(home=home)
            summaries_by_profile = {(item.agent, item.profile): item for item in installation_summaries(result)}
            self.assertEqual(summaries_by_profile[("claude", "default")].observed_calls, 1)
            self.assertEqual(summaries_by_profile[("codex", "default")].observed_calls, 0)
            self.assertEqual(summaries_by_profile[("codex", "default")].shared_observed_calls, 1)
            self.assertEqual(summaries_by_profile[("codex", "default")].status, "Observed via shared location")

    def test_windows_warning_paths_are_redacted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            redacted = _display_warning(r"inaccessible C:\Users\alice\secret.txt", True, Path(temporary))
            self.assertNotIn(r"C:\Users\alice", redacted)
            self.assertIn("<redacted>", redacted)

    def test_shared_target_and_independent_copy_stay_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            shared_root = home / "shared-skills"
            self._skill(shared_root / "review", "Review", "1.0")
            self._skill(home / ".antigravity" / "skills" / "review", "Review", "1.0")
            (home / ".codex").mkdir()
            (home / ".claude").mkdir()
            (home / ".codex" / "skills").symlink_to(shared_root, target_is_directory=True)
            (home / ".claude" / "skills").symlink_to(shared_root, target_is_directory=True)

            result = scan(home=home)
            self.assertEqual(len(shared_groups(result)), 1)
            same_name = [item for item in duplicate_groups(result) if item["kind"] == "same-name"]
            self.assertEqual(len(same_name), 1)
            self.assertEqual(len(same_name[0]["locations"]), 2)

    def test_leaf_symlink_aliases_do_not_create_similar_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            target = home / "shared" / "review"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("# Review\n", encoding="utf-8")
            (home / ".codex" / "skills").mkdir(parents=True)
            (home / ".claude" / "skills").mkdir(parents=True)
            (home / ".codex" / "skills" / "my-skill").symlink_to(target, target_is_directory=True)
            (home / ".claude" / "skills" / "my_skill").symlink_to(target, target_is_directory=True)

            result = scan(home=home)
            self.assertEqual(duplicate_groups(result), [])
            self.assertEqual(len(shared_groups(result)), 1)

    @staticmethod
    def _skill(path: Path, name: str, version: str) -> None:
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(
            f"---\nname: {name}\nversion: {version}\ndescription: test\n---\n\n# Private body\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    unittest.main()

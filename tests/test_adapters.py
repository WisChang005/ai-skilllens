import json
import os
import sqlite3
import shutil
import tempfile
import unittest
from pathlib import Path

from skilllens.scanner import scan


class AdapterFixtureTest(unittest.TestCase):
    def test_all_agent_fixture_formats(self) -> None:
        fixtures = Path(__file__).parent / "fixtures"
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            shutil.copytree(fixtures / "codex", home / ".codex")
            shutil.copytree(fixtures / "claude", home / ".claude")
            (home / ".config").mkdir()
            shutil.copytree(fixtures / "antigravity", home / ".config" / "antigravity")

            result = scan(home=home)
            self.assertEqual({item.agent for item in result.profiles}, {"codex", "claude", "antigravity"})
            self.assertEqual({item.skill_name for item in result.installations}, {"review", "docs", "diagram"})
            self.assertEqual(len(result.usage), 4)
            self.assertTrue(any("unsupported history" in warning for warning in result.warnings))
            self.assertEqual(
                {item.agent for item in result.usage},
                {"codex", "claude", "antigravity"},
            )

    def test_command_boundary_and_directory_slug_alias(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            skill = home / ".codex" / "skills" / "code-reviewer"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("---\nname: Code Reviewer\n---\n", encoding="utf-8")
            (home / ".codex" / "history.jsonl").write_text(
                "\n"
                '{"ts":"2026-01-01T00:00:00Z","text":"/code-reviewer"}\n'
                '{"ts":"2026-01-02T00:00:00Z","text":"/code-reviewer/notes.py"}\n',
                encoding="utf-8",
            )

            result = scan(home=home)
            self.assertEqual(len(result.usage), 1)
            self.assertEqual(result.usage[0].skill_name, "Code Reviewer")
            self.assertEqual(result.warnings, [])

    def test_gemini_antigravity_roots_are_discovered(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            self._write_skill(home / ".gemini" / "config" / "skills" / "diagram", "diagram")
            (home / ".gemini" / "antigravity-cli").mkdir(parents=True)
            (home / ".gemini" / "antigravity-cli" / "history.jsonl").write_text("", encoding="utf-8")
            (home / ".gemini" / "antigravity").mkdir(parents=True)

            result = scan(home=home, agent="antigravity")
            profiles = {(item.agent, item.profile) for item in result.profiles}
            self.assertEqual(profiles, {("antigravity", "default"), ("antigravity", "cli"), ("antigravity", "ide")})
            self.assertEqual([item.skill_name for item in result.installations], ["diagram"])

    def test_opencode_sqlite_skill_events_are_counted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            skill = home / "project" / ".opencode" / "skills" / "twg"
            self._write_skill(skill, "twg")
            (home / ".config" / "opencode").mkdir(parents=True)
            database_dir = home / ".local" / "share" / "opencode"
            database_dir.mkdir(parents=True)
            database = database_dir / "opencode.db"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE part (session_id TEXT, time_created INTEGER, data TEXT)")
            for index in (1, 2):
                connection.execute(
                    "INSERT INTO part VALUES (?, ?, ?)",
                    (
                        f"session-{index}",
                        1760000000000 + index,
                        json.dumps({
                            "type": "tool",
                            "tool": "skill",
                            "callID": f"call-{index}",
                            "state": {
                                "input": {"name": "twg"},
                                "metadata": {"name": "twg", "dir": str(skill)},
                                "status": "completed",
                            },
                        }),
                    ),
                )
            connection.commit()
            connection.close()

            previous_config_home = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = str(home / "external-config")
            try:
                result = scan(home=home, agent="opencode")
            finally:
                if previous_config_home is None:
                    os.environ.pop("XDG_CONFIG_HOME", None)
                else:
                    os.environ["XDG_CONFIG_HOME"] = previous_config_home
            self.assertEqual({item.profile for item in result.profiles}, {"default"})
            self.assertEqual([item.skill_name for item in result.installations], ["twg"])
            self.assertEqual(len(result.usage), 2)
            self.assertEqual({item.confidence for item in result.usage}, {"HIGH"})

    @staticmethod
    def _write_skill(path: Path, name: str) -> None:
        path.mkdir(parents=True)
        (path / "SKILL.md").write_text(f"---\nname: {name}\n---\n", encoding="utf-8")


if __name__ == "__main__":
    unittest.main()

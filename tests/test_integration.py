import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CliIntegrationTest(unittest.TestCase):
    def test_cli_uses_temporary_home(self) -> None:
        fixtures = Path(__file__).parent / "fixtures"
        project = Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            shutil.copytree(fixtures / "codex", home / ".codex")
            environment = {**os.environ, "HOME": str(home), "PYTHONPATH": str(project)}
            completed = subprocess.run(
                [sys.executable, "-m", "skilllens", "scan", "--all", "--json", "--redact-paths"],
                cwd=project,
                env=environment,
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(completed.stdout)
            self.assertEqual(len(payload["profiles"]), 1)
            self.assertEqual(payload["profile_comparison"][0]["observed_calls"], 2)
            self.assertTrue(payload["installations"][0]["path"].startswith("~/"))


if __name__ == "__main__":
    unittest.main()

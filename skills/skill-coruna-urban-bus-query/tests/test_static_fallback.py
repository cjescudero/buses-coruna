from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = SKILL_ROOT / "scripts" / "query_static_fallback.py"


class StaticFallbackScriptTests(unittest.TestCase):
    def run_script(self, *args: str) -> tuple[int, dict]:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        payload = json.loads(completed.stdout)
        return completed.returncode, payload

    def test_find_stop_porta_real(self) -> None:
        code, payload = self.run_script("find-stop", "--name", "porta real")

        self.assertEqual(code, 0)
        self.assertEqual(payload["source"], "fallback_snapshot")
        self.assertEqual(payload["matches"][0]["id"], "1")
        self.assertEqual(payload["matches"][0]["name"], "Porta Real")

    def test_find_stop_by_coordinates(self) -> None:
        code, payload = self.run_script(
            "find-stop",
            "--lat",
            "43.370115",
            "--lon",
            "-8.39585",
            "--radius-m",
            "20",
        )

        self.assertEqual(code, 0)
        self.assertEqual(payload["source"], "fallback_snapshot")
        self.assertEqual([match["id"] for match in payload["matches"]], ["1", "139"])
        self.assertIn("distance_m", payload["matches"][0])

    def test_stop_lines_porta_real(self) -> None:
        code, payload = self.run_script("stop-lines", "--stop-name", "porta real")

        self.assertEqual(code, 0)
        self.assertEqual(payload["source"], "fallback_snapshot")
        self.assertEqual(payload["stop"]["id"], "1")
        self.assertEqual(
            [line["commercial_name"] for line in payload["lines"]],
            ["1", "17", "1A", "2", "23", "23A", "2A", "3A"],
        )


if __name__ == "__main__":
    unittest.main()

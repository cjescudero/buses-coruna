from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_queries import find_stops, load_index


class StaticQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.index = load_index(SKILL_ROOT / "data" / "static_snapshot.json")

    def test_find_stops_by_coordinates_returns_nearby_candidates_with_distance(self) -> None:
        result = find_stops(self.index, lat=43.370115, lon=-8.39585, radius_m=20, limit=10)

        self.assertEqual([match["id"] for match in result["matches"]], ["1", "139"])
        self.assertEqual(result["matches"][0]["distance_m"], 0.0)
        self.assertLess(result["matches"][1]["distance_m"], 10)

    def test_find_stop_cli_accepts_coordinates(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(SKILL_ROOT / "scripts" / "query_static.py"),
                "find-stop",
                "--lat",
                "43.370115",
                "--lon",
                "-8.39585",
                "--radius-m",
                "20",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        payload = json.loads(completed.stdout)
        self.assertEqual(completed.returncode, 0)
        self.assertEqual([match["id"] for match in payload["matches"]], ["1", "139"])
        self.assertIn("distance_m", payload["matches"][0])


if __name__ == "__main__":
    unittest.main()

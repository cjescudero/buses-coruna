from __future__ import annotations

import unittest
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.intent_queries import plan_stop_times_query
from coruna_bus_query.static_queries import load_index


class PlanStopTimesQueryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.index = load_index(SKILL_ROOT / "data" / "static_snapshot.json")

    def test_emilio_gonzalez_lopez_ida_selects_single_directional_stop(self) -> None:
        result = plan_stop_times_query(self.index, stop_query="Emilio González López", direction="ida")

        self.assertTrue(result["ok"])
        self.assertEqual(result["selected_stop"]["id"], "42")
        self.assertEqual(result["selected_stop"]["name"], "Emilio González López, Manuel Azaña")
        self.assertEqual(result["line_ids"], ["1200", "1400", "300", "301"])

    def test_emilio_gonzalez_lopez_vuelta_requires_clarification(self) -> None:
        result = plan_stop_times_query(self.index, stop_query="Emilio González López", direction="vuelta")

        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_clarification"])
        self.assertEqual([candidate["stop"]["id"] for candidate in result["candidate_stops"]], ["89", "553"])

    def test_emilio_gonzalez_lopez_without_direction_requires_specific_stop(self) -> None:
        result = plan_stop_times_query(self.index, stop_query="Emilio González López")

        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_clarification"])
        self.assertEqual(result["street"]["name"], "Emilio González López")
        self.assertEqual(len(result["candidate_stops"]), 4)

    def test_numeric_stop_query_is_supported(self) -> None:
        result = plan_stop_times_query(self.index, stop_query="42", direction="ida")

        self.assertTrue(result["ok"])
        self.assertEqual(result["selected_stop"]["id"], "42")


if __name__ == "__main__":
    unittest.main()

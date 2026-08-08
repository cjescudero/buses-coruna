from __future__ import annotations

import unittest
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_queries import load_index
from coruna_bus_query.stop_overview import build_stop_intent, build_stop_overview


class StopOverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.index = load_index(SKILL_ROOT / "data" / "static_snapshot.json")

    def test_build_stop_overview_merges_live_arrivals(self) -> None:
        arrivals = {
            "stop_id": "1",
            "raw": {"fecha_peticion": "20260424155739"},
            "lines": [
                {
                    "line_id": "100",
                    "buses": [
                        {"bus_id": "b2", "eta_minutes": 8, "distance_meters": 500, "status": "ok"},
                        {"bus_id": "b1", "eta_minutes": 3, "distance_meters": 200, "status": "ok"},
                    ],
                },
                {
                    "line_id": "1700",
                    "buses": [
                        {"bus_id": "b3", "eta_minutes": 5, "distance_meters": 300, "status": "ok"},
                    ],
                },
            ],
        }

        result = build_stop_overview(self.index, "1", arrivals=arrivals)

        self.assertTrue(result["ok"])
        self.assertTrue(result["arrivals_available"])
        line_1 = next(line for line in result["lines"] if line["id"] == "100")
        self.assertEqual(line_1["next_eta_minutes"], 3)
        self.assertEqual([bus["bus_id"] for bus in line_1["buses"]], ["b1", "b2"])
        self.assertEqual(line_1["next_arrival"]["line"], "1")
        self.assertEqual(line_1["next_arrival"]["eta_minutes"], 3)
        self.assertEqual(line_1["next_arrival"]["arrival_time"], "16:00")
        self.assertEqual(line_1["next_arrival"]["bus_id"], "b1")

        line_17 = next(line for line in result["lines"] if line["id"] == "1700")
        self.assertEqual(line_17["next_eta_minutes"], 5)
        self.assertEqual(line_17["next_arrival"]["line"], "17")
        self.assertEqual(line_17["next_arrival"]["arrival_time"], "16:02")

        line_2 = next(line for line in result["lines"] if line["id"] == "200")
        self.assertEqual(line_2["buses"], [])
        self.assertIsNone(line_2["next_eta_minutes"])
        self.assertIsNone(line_2["next_arrival"])
        self.assertEqual([arrival["line"] for arrival in result["next_arrivals"]], ["1", "17"])

    def test_build_stop_overview_keeps_static_result_when_live_unavailable(self) -> None:
        result = build_stop_overview(self.index, "1", arrivals_error="live_api_unavailable")

        self.assertTrue(result["ok"])
        self.assertFalse(result["arrivals_available"])
        self.assertEqual(result["arrivals_message"], "live_api_unavailable")
        self.assertEqual(result["stop"]["id"], "1")
        self.assertTrue(result["lines"])
        self.assertTrue(all(line["buses"] == [] for line in result["lines"]))
        self.assertEqual(result["next_arrivals"], [])

    def test_build_stop_intent_with_numeric_stop_id_keeps_resolution(self) -> None:
        arrivals = {
            "stop_id": "43",
            "raw": {"fecha_peticion": "20260424120000"},
            "lines": [
                {
                    "line_id": "1200",
                    "buses": [
                        {"bus_id": "b1", "eta_minutes": 4, "distance_meters": 250, "status": "ok"},
                    ],
                }
            ],
        }

        result = build_stop_intent(self.index, stop_id="43", arrivals=arrivals)

        self.assertTrue(result["ok"])
        self.assertEqual(result["stop"]["id"], "43")
        self.assertEqual(result["query"]["stop_id"], "43")
        self.assertEqual(result["resolution"]["selected_stop"]["id"], "43")
        line_12 = next(line for line in result["lines"] if line["id"] == "1200")
        self.assertEqual(line_12["next_eta_minutes"], 4)
        self.assertEqual(line_12["next_arrival"]["line"], "12")
        self.assertEqual(line_12["next_arrival"]["arrival_time"], "12:04")

    def test_build_stop_intent_filters_lines_for_directional_query(self) -> None:
        arrivals = {
            "stop_id": "42",
            "lines": [
                {"line_id": "1200", "buses": [{"bus_id": "b1", "eta_minutes": 4, "distance_meters": 250, "status": "ok"}]},
                {"line_id": "1400", "buses": [{"bus_id": "b2", "eta_minutes": 6, "distance_meters": 320, "status": "ok"}]},
                {"line_id": "300", "buses": [{"bus_id": "b3", "eta_minutes": 2, "distance_meters": 120, "status": "ok"}]},
                {"line_id": "301", "buses": [{"bus_id": "b4", "eta_minutes": 7, "distance_meters": 500, "status": "ok"}]},
            ],
        }

        result = build_stop_intent(
            self.index,
            stop_query="Emilio González López",
            direction="ida",
            arrivals=arrivals,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["resolution"]["selected_stop"]["id"], "42")
        self.assertEqual([line["id"] for line in result["lines"]], ["1200", "1400", "300", "301"])

    def test_build_stop_intent_propagates_clarification(self) -> None:
        result = build_stop_intent(self.index, stop_query="Emilio González López", direction="vuelta")

        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_clarification"])


if __name__ == "__main__":
    unittest.main()

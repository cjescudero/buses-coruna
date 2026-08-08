from __future__ import annotations

import json
import unittest
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_queries import load_index, stop_lines
from coruna_bus_query.static_reference import build_static_reference


class StaticReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot_path = SKILL_ROOT / "data" / "static_snapshot.json"
        cls.index = load_index(cls.snapshot_path)
        cls.reference = build_static_reference(json.loads(cls.snapshot_path.read_text()))

    def test_porta_real_is_present_with_expected_stop_id(self) -> None:
        porta_real = self.reference["stops"]["porta real"]

        self.assertEqual(porta_real["stop_id"], "1")
        self.assertEqual(porta_real["name"], "Porta Real")

    def test_porta_real_lines_match_static_query(self) -> None:
        expected = stop_lines(self.index, "1")
        expected_pairs = [
            (line["commercial_name"], sorted({route["kind"] for route in line["serving_routes"]}))
            for line in expected["lines"]
        ]
        actual_pairs = [
            (line["line"], line["kinds"])
            for line in self.reference["stops"]["porta real"]["lines"]
        ]

        self.assertEqual(actual_pairs, expected_pairs)


if __name__ == "__main__":
    unittest.main()

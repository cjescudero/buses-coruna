from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_reference import build_static_reference
from coruna_bus_query.transit_routing import (
    PoiResolutionError,
    find_optimal_transit_route,
    orchestrate_transit_route_request,
    resolve_poi,
)


class TransitRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.snapshot = json.loads((SKILL_ROOT / "data" / "static_snapshot.json").read_text())
        cls.reference = build_static_reference(cls.snapshot)
        cls.pois = json.loads((SKILL_ROOT / "data" / "pois.json").read_text())

    def test_direct_route_between_pois_uses_zero_transfers(self) -> None:
        origin = resolve_poi(self.pois, "Praza de María Pita")
        destination = resolve_poi(self.pois, "Campus de Oza")

        result = find_optimal_transit_route(
            (origin["position"]["lat"], origin["position"]["lon"]),
            (destination["position"]["lat"], destination["position"]["lon"]),
            self.reference,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["strategy"], "direct")
        self.assertEqual(result["transfer_count"], 0)
        self.assertEqual(result["line"]["line_id"], "800")

    def test_direct_route_is_preferred_after_radius_expansion(self) -> None:
        origin = resolve_poi(self.pois, "Campus de Elviña")
        destination = resolve_poi(self.pois, "Hospital Abente y Lago")

        result = find_optimal_transit_route(
            (origin["position"]["lat"], origin["position"]["lon"]),
            (destination["position"]["lat"], destination["position"]["lon"]),
            self.reference,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["strategy"], "direct")
        self.assertEqual(result["transfer_count"], 0)
        self.assertEqual(result["radius_used_m"], 800)

    def test_one_transfer_is_used_only_after_direct_search_exhausted(self) -> None:
        origin = resolve_poi(self.pois, "Campus de Elviña")
        destination = resolve_poi(self.pois, "Campus de Oza")

        result = find_optimal_transit_route(
            (origin["position"]["lat"], origin["position"]["lon"]),
            (destination["position"]["lat"], destination["position"]["lon"]),
            self.reference,
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["strategy"], "one_transfer")
        self.assertEqual(result["transfer_count"], 1)
        self.assertEqual(result["first_leg"]["line"]["line_id"], "2451")
        self.assertEqual(result["second_leg"]["line"]["line_id"], "1200")
        self.assertEqual(result["transfer_stop"]["id"], "129")

    def test_missing_poi_is_marked_for_external_resolution(self) -> None:
        with self.assertRaises(PoiResolutionError) as raised:
            resolve_poi(self.pois, "Universidad Inventada")

        self.assertEqual(raised.exception.reason, "not_found")

    def test_ambiguous_poi_requests_clarification(self) -> None:
        with self.assertRaises(PoiResolutionError) as raised:
            resolve_poi(self.pois, "Campus")

        self.assertEqual(raised.exception.reason, "ambiguous")
        self.assertGreaterEqual(len(raised.exception.candidates), 2)

    def test_route_poi_returns_structured_semantic_resolution_error(self) -> None:
        script_path = SKILL_ROOT / "scripts" / "query_static.py"
        completed = subprocess.run(
            [
                sys.executable,
                str(script_path),
                "route-poi",
                "--from-poi",
                "Universidad Inventada",
                "--to-poi",
                "Campus de Oza",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        payload = json.loads(completed.stdout)
        self.assertEqual(completed.returncode, 2)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["needs_semantic_resolution"])
        self.assertEqual(payload["reason"], "not_found")

    def test_orchestrator_requests_origin_when_missing(self) -> None:
        result = orchestrate_transit_route_request(
            reference_data=self.reference,
            pois_data=self.pois,
            destination_query="Campus de Oza",
        )

        self.assertFalse(result["ok"])
        self.assertTrue(result["needs_user_input"])
        self.assertEqual(result["missing_fields"], ["origin"])

    def test_orchestrator_can_mix_external_coordinates_with_local_destination(self) -> None:
        result = orchestrate_transit_route_request(
            reference_data=self.reference,
            pois_data=self.pois,
            origin_query="Universidad Inventada",
            origin_position=(43.3315, -8.4118),
            destination_query="Campus de Oza",
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], "resolved")
        self.assertEqual(result["resolution"]["origin"]["source"], "provided_coordinates")
        self.assertEqual(result["resolution"]["destination"]["source"], "local_poi_catalog")

    def test_route_intent_returns_missing_origin_status(self) -> None:
        script_path = SKILL_ROOT / "scripts" / "query_static.py"
        completed = subprocess.run(
            [
                sys.executable,
                str(script_path),
                "route-intent",
                "--to-query",
                "Campus de Oza",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        payload = json.loads(completed.stdout)
        self.assertEqual(completed.returncode, 2)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["needs_user_input"])
        self.assertEqual(payload["status"], "needs_user_input")


if __name__ == "__main__":
    unittest.main()

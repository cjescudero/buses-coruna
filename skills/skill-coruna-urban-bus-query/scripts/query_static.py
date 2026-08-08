#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_queries import (
    LookupFailure,
    find_lines,
    find_stops,
    line_stops,
    load_index,
    resolve_line,
    resolve_stop,
    route_between,
    stop_lines,
)
from coruna_bus_query.intent_queries import plan_stop_times_query
from coruna_bus_query.transit_routing import (
    PoiResolutionError,
    find_optimal_transit_route,
    orchestrate_transit_route_request,
    resolve_poi,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Query the static A Coruña bus snapshot.")
    parser.add_argument(
        "--snapshot",
        default=str(SKILL_ROOT / "data" / "static_snapshot.json"),
    )
    parser.add_argument(
        "--reference",
        default=str(SKILL_ROOT / "data" / "reference" / "stops_and_lines.json"),
    )
    parser.add_argument(
        "--pois",
        default=str(SKILL_ROOT / "data" / "pois.json"),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    stop_parser = subparsers.add_parser("find-stop")
    stop_parser.add_argument("--id")
    stop_parser.add_argument("--name")
    stop_parser.add_argument("--lat", type=float)
    stop_parser.add_argument("--lon", type=float)
    stop_parser.add_argument("--radius-m", type=int, default=250)
    stop_parser.add_argument("--similar-distance-m", type=int, default=25)
    stop_parser.add_argument("--limit", type=int, default=10)

    line_parser = subparsers.add_parser("find-line")
    line_parser.add_argument("--id")
    line_parser.add_argument("--name")
    line_parser.add_argument("--limit", type=int, default=10)

    stop_lines_parser = subparsers.add_parser("stop-lines")
    stop_lines_parser.add_argument("--stop-id")
    stop_lines_parser.add_argument("--stop-name")

    plan_stop_times_parser = subparsers.add_parser("plan-stop-times")
    plan_stop_times_parser.add_argument("--stop-query", required=True)
    plan_stop_times_parser.add_argument("--direction", choices=["ida", "vuelta"])

    line_stops_parser = subparsers.add_parser("line-stops")
    line_stops_parser.add_argument("--line-id")
    line_stops_parser.add_argument("--line-name")
    line_stops_parser.add_argument("--route-id")
    line_stops_parser.add_argument("--route-index", type=int)

    route_parser = subparsers.add_parser("route-between")
    route_parser.add_argument("--from-stop", required=True)
    route_parser.add_argument("--to-stop", required=True)
    route_parser.add_argument("--limit", type=int, default=10)

    route_coordinates_parser = subparsers.add_parser("route-coordinates")
    route_coordinates_parser.add_argument("--origin-lat", required=True, type=float)
    route_coordinates_parser.add_argument("--origin-lon", required=True, type=float)
    route_coordinates_parser.add_argument("--destination-lat", required=True, type=float)
    route_coordinates_parser.add_argument("--destination-lon", required=True, type=float)
    route_coordinates_parser.add_argument("--initial-radius", type=int, default=400)
    route_coordinates_parser.add_argument("--max-radius", type=int, default=800)
    route_coordinates_parser.add_argument("--radius-step", type=int, default=150)

    route_poi_parser = subparsers.add_parser("route-poi")
    route_poi_parser.add_argument("--from-poi", required=True)
    route_poi_parser.add_argument("--to-poi", required=True)
    route_poi_parser.add_argument("--initial-radius", type=int, default=400)
    route_poi_parser.add_argument("--max-radius", type=int, default=800)
    route_poi_parser.add_argument("--radius-step", type=int, default=150)

    route_intent_parser = subparsers.add_parser("route-intent")
    route_intent_parser.add_argument("--from-query")
    route_intent_parser.add_argument("--to-query")
    route_intent_parser.add_argument("--origin-lat", type=float)
    route_intent_parser.add_argument("--origin-lon", type=float)
    route_intent_parser.add_argument("--destination-lat", type=float)
    route_intent_parser.add_argument("--destination-lon", type=float)
    route_intent_parser.add_argument("--initial-radius", type=int, default=400)
    route_intent_parser.add_argument("--max-radius", type=int, default=800)
    route_intent_parser.add_argument("--radius-step", type=int, default=150)
    return parser.parse_args()


def main() -> int:
    try:
        args = parse_args()
        index = load_index(args.snapshot)

        if args.command == "find-stop":
            result = find_stops(
                index,
                stop_id=args.id,
                name=args.name,
                lat=args.lat,
                lon=args.lon,
                radius_m=args.radius_m,
                similar_distance_m=args.similar_distance_m,
                limit=args.limit,
            )
        elif args.command == "find-line":
            result = find_lines(index, line_id=args.id, name=args.name, limit=args.limit)
        elif args.command == "stop-lines":
            stop = resolve_stop(index, args.stop_id or args.stop_name)
            result = stop_lines(index, stop["id"])
        elif args.command == "plan-stop-times":
            result = plan_stop_times_query(index, stop_query=args.stop_query, direction=args.direction)
        elif args.command == "line-stops":
            line = resolve_line(index, args.line_id or args.line_name)
            result = line_stops(index, line_id=line["id"], route_id=args.route_id, route_index=args.route_index)
        elif args.command == "route-coordinates":
            reference = json.loads(Path(args.reference).read_text())
            result = find_optimal_transit_route(
                (args.origin_lat, args.origin_lon),
                (args.destination_lat, args.destination_lon),
                reference,
                initial_radius_m=args.initial_radius,
                max_radius_m=args.max_radius,
                radius_step_m=args.radius_step,
            )
        elif args.command == "route-poi":
            reference = json.loads(Path(args.reference).read_text())
            pois = json.loads(Path(args.pois).read_text())
            origin_poi = resolve_poi(pois, args.from_poi)
            destination_poi = resolve_poi(pois, args.to_poi)
            result = find_optimal_transit_route(
                (origin_poi["position"]["lat"], origin_poi["position"]["lon"]),
                (destination_poi["position"]["lat"], destination_poi["position"]["lon"]),
                reference,
                initial_radius_m=args.initial_radius,
                max_radius_m=args.max_radius,
                radius_step_m=args.radius_step,
            )
            result["origin_poi"] = origin_poi
            result["destination_poi"] = destination_poi
        elif args.command == "route-intent":
            reference = json.loads(Path(args.reference).read_text())
            pois = json.loads(Path(args.pois).read_text())
            origin_position = _optional_lat_lon(args.origin_lat, args.origin_lon, "origin")
            destination_position = _optional_lat_lon(args.destination_lat, args.destination_lon, "destination")
            result = orchestrate_transit_route_request(
                reference_data=reference,
                pois_data=pois,
                origin_query=args.from_query,
                destination_query=args.to_query,
                origin_position=origin_position,
                destination_position=destination_position,
                initial_radius_m=args.initial_radius,
                max_radius_m=args.max_radius,
                radius_step_m=args.radius_step,
            )
        else:
            from_stop = resolve_stop(index, args.from_stop)
            to_stop = resolve_stop(index, args.to_stop)
            result = route_between(index, from_stop_id=from_stop["id"], to_stop_id=to_stop["id"], limit=args.limit)

        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok", True) else 2
    except PoiResolutionError as exc:
        payload = {
            "ok": False,
            "reason": exc.reason,
            "message": str(exc),
            "query": {"poi": exc.query},
            "needs_clarification": exc.reason == "ambiguous",
            "needs_semantic_resolution": exc.reason == "not_found",
        }
        if exc.reason == "not_found":
            payload["suggested_next_step"] = "Resolve the POI to coordinates outside the local catalog and rerun route-coordinates."
        if exc.candidates:
            payload["candidate_pois"] = exc.candidates
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 2
    except LookupFailure as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 2


def _optional_lat_lon(lat: float | None, lon: float | None, role: str) -> tuple[float, float] | None:
    if lat is None and lon is None:
        return None
    if lat is None or lon is None:
        raise ValueError(f"Both {role} latitude and longitude are required together.")
    return (lat, lon)


if __name__ == "__main__":
    raise SystemExit(main())

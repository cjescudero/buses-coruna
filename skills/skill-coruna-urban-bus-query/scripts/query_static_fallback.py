#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from math import atan2, cos, radians, sin, sqrt
import re
import unicodedata
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = SKILL_ROOT / "data" / "static_snapshot.json"


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def load_snapshot(snapshot_path: Path) -> dict[str, Any]:
    return json.loads(snapshot_path.read_text())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fallback static snapshot queries for A Coruña buses.")
    parser.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT))
    subparsers = parser.add_subparsers(dest="command", required=True)

    find_stop = subparsers.add_parser("find-stop")
    find_stop.add_argument("--id")
    find_stop.add_argument("--name")
    find_stop.add_argument("--lat", type=float)
    find_stop.add_argument("--lon", type=float)
    find_stop.add_argument("--radius-m", type=int, default=250)
    find_stop.add_argument("--similar-distance-m", type=int, default=25)
    find_stop.add_argument("--limit", type=int, default=10)

    stop_lines = subparsers.add_parser("stop-lines")
    stop_lines.add_argument("--stop-id")
    stop_lines.add_argument("--stop-name")
    return parser.parse_args()


def find_stops(
    snapshot: dict[str, Any],
    stop_id: str | None = None,
    name: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_m: int = 250,
    similar_distance_m: int = 25,
    limit: int = 10,
) -> dict[str, Any]:
    stops_by_id = snapshot.get("stops_by_id", {})
    if lat is not None or lon is not None:
        matches = find_nearby_stops(
            stops_by_id=stops_by_id,
            lat=lat,
            lon=lon,
            radius_m=radius_m,
            limit=limit,
            similar_distance_m=similar_distance_m,
        )
        return {
            "matches": matches,
            "query": {
                "id": stop_id,
                "name": name,
                "lat": lat,
                "lon": lon,
                "radius_m": radius_m,
                "similar_distance_m": similar_distance_m,
            },
            "source": "fallback_snapshot",
        }

    if stop_id:
        stop = stops_by_id.get(str(stop_id))
        matches = [format_stop(stop)] if stop else []
        return {"matches": matches, "query": {"id": stop_id, "name": name}, "source": "fallback_snapshot"}

    normalized_query = normalize_text(name)
    scored = []
    for stop in stops_by_id.values():
        search_text = normalize_text(f"{stop.get('name', '')} {stop.get('id', '')}")
        score = score_match(normalized_query, search_text)
        if score is None:
            continue
        scored.append((score, format_stop(stop)))

    scored.sort(key=lambda item: item[0])
    return {
        "matches": [item[1] for item in scored[:limit]],
        "query": {"id": stop_id, "name": name},
        "source": "fallback_snapshot",
    }


def find_nearby_stops(
    *,
    stops_by_id: dict[str, Any],
    lat: float | None,
    lon: float | None,
    radius_m: int,
    limit: int,
    similar_distance_m: int,
) -> list[dict[str, Any]]:
    if lat is None or lon is None:
        raise ValueError("Both latitude and longitude are required for nearby stop search.")
    if radius_m <= 0:
        raise ValueError("Search radius must be greater than zero.")
    if limit <= 0:
        raise ValueError("Limit must be greater than zero.")

    scored = []
    for stop in stops_by_id.values():
        position = stop.get("position", {})
        stop_lat = position.get("lat")
        stop_lon = position.get("lon")
        if stop_lat is None or stop_lon is None:
            continue
        distance_m = haversine_distance_m(lat, lon, float(stop_lat), float(stop_lon))
        if distance_m <= radius_m:
            formatted = format_stop(stop)
            formatted["distance_m"] = round(distance_m, 1)
            scored.append((distance_m, formatted))

    scored.sort(key=lambda item: (item[0], item[1]["name"], item[1]["id"]))
    if len(scored) <= limit:
        return [item[1] for item in scored]

    cutoff_distance = scored[limit - 1][0]
    inclusive_cutoff = cutoff_distance + max(0, similar_distance_m)
    return [item[1] for item in scored if item[0] <= inclusive_cutoff]


def resolve_stop(snapshot: dict[str, Any], stop_id: str | None, stop_name: str | None) -> dict[str, Any]:
    matches = find_stops(snapshot, stop_id=stop_id, name=stop_name, limit=5)["matches"]
    if not matches:
        value = stop_id or stop_name or ""
        raise ValueError(f"No stop matches found for '{value}'.")
    if len(matches) == 1:
        return matches[0]

    raw_value = normalize_text(stop_name or stop_id or "")
    exact = [match for match in matches if normalize_text(match["name"]) == raw_value]
    if len(exact) == 1:
        return exact[0]

    options = ", ".join(f"{match['name']} [{match['id']}]" for match in matches[:5])
    raise ValueError(f"Ambiguous stop '{stop_name or stop_id}'. Possible matches: {options}.")


def stop_lines_query(snapshot: dict[str, Any], stop_id: str | None, stop_name: str | None) -> dict[str, Any]:
    stop = resolve_stop(snapshot, stop_id=stop_id, stop_name=stop_name)
    lines_by_id = snapshot.get("lines_by_id", {})
    routes_by_id = snapshot.get("routes_by_id", {})

    lines = []
    for line_id in stop.get("line_ids", []):
        line = dict(lines_by_id.get(line_id, {}))
        if not line:
            continue
        serving_routes = []
        for route_id in line.get("route_ids", []):
            route = routes_by_id.get(route_id, {})
            stop_ids = route.get("stop_ids", [])
            if stop["id"] not in stop_ids:
                continue
            serving_routes.append(
                {
                    "kind": route.get("kind"),
                    "route_id": route_id,
                    "route_index": route.get("route_index"),
                    "stop_index": stop_ids.index(stop["id"]),
                }
            )
        line["serving_routes"] = serving_routes
        lines.append(line)

    lines.sort(key=lambda line: (line.get("commercial_name", ""), line.get("id", "")))
    return {"stop": stop, "lines": lines, "source": "fallback_snapshot"}


def format_stop(stop: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(stop.get("id", "")),
        "line_ids": [str(line_id) for line_id in stop.get("line_ids", [])],
        "name": stop.get("name", ""),
        "position": dict(stop.get("position", {})),
    }


def score_match(query: str, search_text: str) -> tuple[int, int, str] | None:
    if not query:
        return None
    if search_text == query:
        return (0, 0, search_text)
    if search_text.startswith(query):
        return (1, len(search_text), search_text)
    if query in search_text:
        return (2, len(search_text), search_text)
    query_terms = query.split()
    if all(term in search_text for term in query_terms):
        return (3, len(search_text), search_text)
    return None


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_rad = radians(lat1)
    lat2_rad = radians(lat2)
    delta_lat = radians(lat2 - lat1)
    delta_lon = radians(lon2 - lon1)
    arc = sin(delta_lat / 2) ** 2 + cos(lat1_rad) * cos(lat2_rad) * sin(delta_lon / 2) ** 2
    return 2 * 6371000 * atan2(sqrt(arc), sqrt(1 - arc))


def main() -> int:
    args = parse_args()
    snapshot = load_snapshot(Path(args.snapshot))
    try:
        if args.command == "find-stop":
            result = find_stops(
                snapshot,
                stop_id=args.id,
                name=args.name,
                lat=args.lat,
                lon=args.lon,
                radius_m=args.radius_m,
                similar_distance_m=args.similar_distance_m,
                limit=args.limit,
            )
        else:
            result = stop_lines_query(snapshot, stop_id=args.stop_id, stop_name=args.stop_name)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc), "source": "fallback_snapshot"}, ensure_ascii=False, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

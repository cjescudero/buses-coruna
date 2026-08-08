from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import normalize_text


def build_static_reference(snapshot: dict[str, Any]) -> dict[str, Any]:
    stops_by_id = snapshot.get("stops_by_id", {})
    lines_by_id = snapshot.get("lines_by_id", {})
    routes_by_id = snapshot.get("routes_by_id", {})

    stops = {}
    compact_stops_by_id = {}
    for stop in stops_by_id.values():
        line_entries = []
        for line_id in stop.get("line_ids", []):
            line = lines_by_id.get(line_id)
            if not line:
                continue
            kinds = sorted(_line_kinds_for_stop(routes_by_id, line.get("route_ids", []), stop.get("id", "")))
            line_entries.append(
                {
                    "line": line.get("commercial_name", ""),
                    "line_id": line.get("id", ""),
                    "destination_name": line.get("destination_name", ""),
                    "origin_name": line.get("origin_name", ""),
                    "kinds": kinds,
                }
            )

        line_entries.sort(key=lambda item: (item["line"], item["line_id"]))
        stop_id = str(stop.get("id", ""))
        stop_name = stop.get("name", "")
        compact_stop = {
            "stop_id": stop_id,
            "name": stop_name,
            "position": dict(stop.get("position", {})),
            "lines": line_entries,
        }
        stops[normalize_text(stop_name)] = compact_stop
        compact_stops_by_id[stop_id] = compact_stop

    compact_lines_by_id = {}
    for line in lines_by_id.values():
        line_id = str(line.get("id", ""))
        compact_lines_by_id[line_id] = {
            "line": line.get("commercial_name", ""),
            "line_id": line_id,
            "origin_name": line.get("origin_name", ""),
            "destination_name": line.get("destination_name", ""),
            "route_variants": [
                {
                    "route_id": route_id,
                    "kind": routes_by_id.get(route_id, {}).get("kind", ""),
                    "route_index": routes_by_id.get(route_id, {}).get("route_index"),
                    "stop_ids": list(routes_by_id.get(route_id, {}).get("stop_ids", [])),
                }
                for route_id in line.get("route_ids", [])
            ],
        }

    return {
        "metadata": {
            "source_snapshot_timestamp": snapshot.get("metadata", {}).get("raw_update_timestamp", ""),
            "stop_count": len(stops_by_id),
            "line_count": len(lines_by_id),
            "route_count": len(routes_by_id),
        },
        "lines_by_id": compact_lines_by_id,
        "stops": stops,
        "stops_by_id": compact_stops_by_id,
    }


def save_static_reference(reference: dict[str, Any], output_path: str | Path) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(reference, ensure_ascii=False, indent=2) + "\n")


def _line_kinds_for_stop(routes_by_id: dict[str, dict[str, Any]], route_ids: list[str], stop_id: str) -> set[str]:
    kinds = set()
    for route_id in route_ids:
        route = routes_by_id.get(route_id, {})
        if stop_id in route.get("stop_ids", []):
            kind = route.get("kind")
            if kind:
                kinds.add(kind)
    return kinds

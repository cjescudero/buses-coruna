from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .common import coerce_str, normalize_text
from .transit_routing import haversine_distance_m


class LookupFailure(ValueError):
    """Raised when a stop or line cannot be resolved unambiguously."""


def load_index(snapshot_path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(snapshot_path).read_text())
    stops_by_id = data.get("stops_by_id", {})
    lines_by_id = data.get("lines_by_id", {})
    routes_by_id = data.get("routes_by_id", {})

    stop_records = []
    for stop in stops_by_id.values():
        record = dict(stop)
        record["_search"] = normalize_text(f"{stop.get('name', '')} {stop.get('id', '')}")
        stop_records.append(record)

    line_records = []
    for line in lines_by_id.values():
        record = dict(line)
        search_parts = [
            line.get("commercial_name", ""),
            line.get("id", ""),
            line.get("origin_name", ""),
            line.get("destination_name", ""),
        ]
        record["_search"] = normalize_text(" ".join(search_parts))
        line_records.append(record)

    return {
        "fares": data.get("fares", []),
        "fare_observations": data.get("fare_observations", []),
        "lines_by_id": lines_by_id,
        "line_records": line_records,
        "metadata": data.get("metadata", {}),
        "routes_by_id": routes_by_id,
        "stop_records": stop_records,
        "stops_by_id": stops_by_id,
    }


def find_stops(
    index: dict[str, Any],
    stop_id: str | None = None,
    name: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    radius_m: int = 250,
    similar_distance_m: int = 25,
    limit: int = 10,
) -> dict[str, Any]:
    if lat is not None or lon is not None:
        matches = _find_nearby_stops(
            index=index,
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
        }

    matches = _search_records(
        records=index["stop_records"],
        records_by_id=index["stops_by_id"],
        exact_id=stop_id,
        query=name,
        limit=limit,
        formatter=lambda stop: _format_stop(index, stop["id"]),
    )
    return {"matches": matches, "query": {"id": stop_id, "name": name}}


def find_lines(index: dict[str, Any], line_id: str | None = None, name: str | None = None, limit: int = 10) -> dict[str, Any]:
    matches = _search_records(
        records=index["line_records"],
        records_by_id=index["lines_by_id"],
        exact_id=line_id,
        query=name,
        limit=limit,
        formatter=lambda line: _format_line(index, line["id"]),
    )
    return {"matches": matches, "query": {"id": line_id, "name": name}}


def resolve_stop(index: dict[str, Any], value: str | None) -> dict[str, Any]:
    if not value:
        raise LookupFailure("Missing stop identifier or stop name.")
    matches = find_stops(index, stop_id=value if str(value).isdigit() else None, name=None if str(value).isdigit() else value, limit=5)["matches"]
    return _resolve_single("stop", value, matches)


def resolve_line(index: dict[str, Any], value: str | None) -> dict[str, Any]:
    if not value:
        raise LookupFailure("Missing line identifier or line name.")
    matches = find_lines(index, line_id=value if str(value).isdigit() else None, name=None if str(value).isdigit() else value, limit=5)["matches"]
    return _resolve_single("line", value, matches)


def stop_lines(index: dict[str, Any], stop_id: str) -> dict[str, Any]:
    stop = _format_stop(index, stop_id)
    lines = []
    for line_id in stop["line_ids"]:
        line = _format_line(index, line_id)
        serving_routes = []
        for route_id in line.get("route_ids", []):
            route = index["routes_by_id"][route_id]
            stop_ids = route.get("stop_ids", [])
            if stop_id not in stop_ids:
                continue
            serving_routes.append(
                {
                    "kind": route.get("kind"),
                    "route_id": route_id,
                    "route_index": route.get("route_index"),
                    "stop_index": stop_ids.index(stop_id),
                }
            )
        line["serving_routes"] = serving_routes
        lines.append(line)
    lines.sort(key=lambda line: (line["commercial_name"], line["id"]))
    return {"stop": stop, "lines": lines}


def line_stops(
    index: dict[str, Any],
    line_id: str,
    route_id: str | None = None,
    route_index: int | None = None,
) -> dict[str, Any]:
    line = _format_line(index, line_id)
    route_ids = line["route_ids"]
    if route_id:
        route_ids = [rid for rid in route_ids if rid == coerce_str(route_id)]
    if route_index is not None:
        route_ids = [rid for rid in route_ids if index["routes_by_id"][rid].get("route_index") == route_index]

    routes = []
    for rid in route_ids:
        route = dict(index["routes_by_id"][rid])
        route["stops"] = [_format_stop(index, sid) for sid in route.get("stop_ids", [])]
        routes.append(route)

    routes.sort(key=lambda route: (route.get("route_index", 999), route["id"]))
    return {"line": line, "routes": routes}


def route_between(index: dict[str, Any], from_stop_id: str, to_stop_id: str, limit: int = 10) -> dict[str, Any]:
    from_stop = _format_stop(index, from_stop_id)
    to_stop = _format_stop(index, to_stop_id)

    direct = []
    for route in index["routes_by_id"].values():
        stop_ids = route.get("stop_ids", [])
        if from_stop_id in stop_ids and to_stop_id in stop_ids:
            from_idx = stop_ids.index(from_stop_id)
            to_idx = stop_ids.index(to_stop_id)
            if from_idx < to_idx:
                direct.append(_route_option(index, route, from_idx, to_idx))

    direct.sort(key=lambda item: (item["stop_count"], item["line"]["commercial_name"], item["route"]["id"]))

    transfers = []
    from_routes = [route for route in index["routes_by_id"].values() if from_stop_id in route.get("stop_ids", [])]
    to_routes = [route for route in index["routes_by_id"].values() if to_stop_id in route.get("stop_ids", [])]

    seen_transfer_keys = set()
    for first in from_routes:
        first_stop_ids = first.get("stop_ids", [])
        from_idx = first_stop_ids.index(from_stop_id)
        downstream = first_stop_ids[from_idx + 1 :]
        for second in to_routes:
            second_stop_ids = second.get("stop_ids", [])
            to_idx = second_stop_ids.index(to_stop_id)
            upstream = set(second_stop_ids[:to_idx])
            for transfer_stop_id in downstream:
                if transfer_stop_id not in upstream:
                    continue
                transfer_key = (first["id"], second["id"], transfer_stop_id)
                if transfer_key in seen_transfer_keys:
                    continue
                seen_transfer_keys.add(transfer_key)
                transfer_from_idx = first_stop_ids.index(transfer_stop_id)
                transfer_to_idx = second_stop_ids.index(transfer_stop_id)
                transfers.append(
                    {
                        "first_leg": _route_option(index, first, from_idx, transfer_from_idx),
                        "second_leg": _route_option(index, second, transfer_to_idx, to_idx),
                        "total_stop_count": transfer_from_idx - from_idx + to_idx - transfer_to_idx,
                        "transfer_stop": _format_stop(index, transfer_stop_id),
                    }
                )

    transfers.sort(
        key=lambda item: (
            item["total_stop_count"],
            item["first_leg"]["line"]["commercial_name"],
            item["second_leg"]["line"]["commercial_name"],
        )
    )

    return {
        "from_stop": from_stop,
        "to_stop": to_stop,
        "direct_options": direct[:limit],
        "transfer_options": transfers[:limit],
    }


def _search_records(
    records: list[dict[str, Any]],
    records_by_id: dict[str, dict[str, Any]],
    exact_id: str | None,
    query: str | None,
    limit: int,
    formatter,
) -> list[dict[str, Any]]:
    if exact_id:
        record = records_by_id.get(coerce_str(exact_id))
        return [formatter(record)] if record else []

    normalized_query = normalize_text(query)
    if not normalized_query:
        return []

    scored = []
    for record in records:
        search_text = record.get("_search", "")
        score = _score_match(normalized_query, search_text)
        if score is None:
            continue
        scored.append((score, formatter(record)))

    scored.sort(key=lambda item: item[0])
    return [item[1] for item in scored[:limit]]


def _find_nearby_stops(
    *,
    index: dict[str, Any],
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
    for stop in index["stop_records"]:
        position = stop.get("position", {})
        stop_lat = position.get("lat")
        stop_lon = position.get("lon")
        if stop_lat is None or stop_lon is None:
            continue
        distance_m = haversine_distance_m(lat, lon, float(stop_lat), float(stop_lon))
        if distance_m <= radius_m:
            formatted = _format_stop(index, stop["id"])
            formatted["distance_m"] = round(distance_m, 1)
            scored.append((distance_m, formatted))

    scored.sort(key=lambda item: (item[0], item[1]["name"], item[1]["id"]))
    if len(scored) <= limit:
        return [item[1] for item in scored]

    cutoff_distance = scored[limit - 1][0]
    inclusive_cutoff = cutoff_distance + max(0, similar_distance_m)
    return [item[1] for item in scored if item[0] <= inclusive_cutoff]


def _score_match(query: str, search_text: str) -> tuple[int, int, str] | None:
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


def _resolve_single(kind: str, original_value: str, matches: list[dict[str, Any]]) -> dict[str, Any]:
    if not matches:
        raise LookupFailure(f"No {kind} matches found for '{original_value}'.")
    if len(matches) == 1:
        return matches[0]

    normalized_original = normalize_text(original_value)
    exact_name_matches = [
        match for match in matches if normalize_text(match.get("name") or match.get("commercial_name")) == normalized_original
    ]
    if len(exact_name_matches) == 1:
        return exact_name_matches[0]

    options = ", ".join(_display_match(kind, match) for match in matches[:5])
    raise LookupFailure(f"Ambiguous {kind} '{original_value}'. Possible matches: {options}.")


def _display_match(kind: str, match: dict[str, Any]) -> str:
    if kind == "stop":
        return f"{match['name']} [{match['id']}]"
    return f"{match['commercial_name']} [{match['id']}]"


def _format_stop(index: dict[str, Any], stop_id: str) -> dict[str, Any]:
    stop = dict(index["stops_by_id"][coerce_str(stop_id)])
    stop["id"] = coerce_str(stop["id"])
    stop["line_ids"] = [coerce_str(line_id) for line_id in stop.get("line_ids", [])]
    return stop


def _format_line(index: dict[str, Any], line_id: str) -> dict[str, Any]:
    line = dict(index["lines_by_id"][coerce_str(line_id)])
    line["id"] = coerce_str(line["id"])
    line["route_ids"] = [coerce_str(route_id) for route_id in line.get("route_ids", [])]
    return line


def _route_option(index: dict[str, Any], route: dict[str, Any], from_idx: int, to_idx: int) -> dict[str, Any]:
    route_data = dict(route)
    stop_ids = route_data.get("stop_ids", [])
    segment_stop_ids = stop_ids[from_idx : to_idx + 1]
    return {
        "from_index": from_idx,
        "line": _format_line(index, route_data["line_id"]),
        "route": route_data,
        "stop_count": max(0, to_idx - from_idx),
        "stops": [_format_stop(index, stop_id) for stop_id in segment_stop_ids],
        "to_index": to_idx,
    }

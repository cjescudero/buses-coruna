from __future__ import annotations

from math import atan2, cos, radians, sin, sqrt
from typing import Any

from .common import normalize_text

DEFAULT_INITIAL_RADIUS_M = 400
DEFAULT_MAX_RADIUS_M = 800
DEFAULT_RADIUS_STEP_M = 150


class PoiResolutionError(ValueError):
    def __init__(self, query: str, reason: str, message: str, candidates: list[dict[str, Any]] | None = None) -> None:
        super().__init__(message)
        self.query = query
        self.reason = reason
        self.candidates = candidates or []


def orchestrate_transit_route_request(
    *,
    reference_data: dict[str, Any],
    pois_data: dict[str, Any],
    origin_query: str | None = None,
    destination_query: str | None = None,
    origin_position: tuple[float, float] | None = None,
    destination_position: tuple[float, float] | None = None,
    initial_radius_m: int = DEFAULT_INITIAL_RADIUS_M,
    max_radius_m: int = DEFAULT_MAX_RADIUS_M,
    radius_step_m: int = DEFAULT_RADIUS_STEP_M,
) -> dict[str, Any]:
    missing_fields = []
    if origin_position is None and not _has_text(origin_query):
        missing_fields.append("origin")
    if destination_position is None and not _has_text(destination_query):
        missing_fields.append("destination")
    if missing_fields:
        return {
            "ok": False,
            "status": "needs_user_input",
            "needs_user_input": True,
            "missing_fields": missing_fields,
            "message": _missing_fields_message(missing_fields),
            "suggested_next_step": "Ask the user for the missing place before routing.",
        }

    origin_resolution = _resolve_route_endpoint(
        role="origin",
        query=origin_query,
        position=origin_position,
        pois_data=pois_data,
    )
    if not origin_resolution["ok"]:
        return origin_resolution

    destination_resolution = _resolve_route_endpoint(
        role="destination",
        query=destination_query,
        position=destination_position,
        pois_data=pois_data,
    )
    if not destination_resolution["ok"]:
        return destination_resolution

    route = find_optimal_transit_route(
        origin_resolution["position"],
        destination_resolution["position"],
        reference_data,
        initial_radius_m=initial_radius_m,
        max_radius_m=max_radius_m,
        radius_step_m=radius_step_m,
    )
    route["status"] = "resolved"
    route["resolution"] = {
        "origin": _resolution_payload(origin_resolution),
        "destination": _resolution_payload(destination_resolution),
    }
    return route


def find_optimal_transit_route(
    origin_lat_lon: tuple[float, float],
    destination_lat_lon: tuple[float, float],
    json_data: dict[str, Any],
    *,
    initial_radius_m: int = DEFAULT_INITIAL_RADIUS_M,
    max_radius_m: int = DEFAULT_MAX_RADIUS_M,
    radius_step_m: int = DEFAULT_RADIUS_STEP_M,
) -> dict[str, Any]:
    network = _build_network(json_data)
    origin_lat, origin_lon = origin_lat_lon
    destination_lat, destination_lon = destination_lat_lon

    search_steps = []
    for radius in _radius_sequence(initial_radius_m, max_radius_m, radius_step_m):
        origin_candidates = _find_nearby_stops(network, origin_lat, origin_lon, radius)
        destination_candidates = _find_nearby_stops(network, destination_lat, destination_lon, radius)
        direct_options = _find_direct_options(network, origin_candidates, destination_candidates)
        search_steps.append(
            {
                "radius_m": radius,
                "origin_candidate_count": len(origin_candidates),
                "destination_candidate_count": len(destination_candidates),
                "direct_option_count": len(direct_options),
            }
        )
        if direct_options:
            best = min(direct_options, key=_direct_option_sort_key)
            return _success_payload(
                origin_lat_lon=origin_lat_lon,
                destination_lat_lon=destination_lat_lon,
                strategy="direct",
                radius_used_m=radius,
                selected=best,
                search_steps=search_steps,
                initial_radius_m=initial_radius_m,
                max_radius_m=max_radius_m,
                radius_step_m=radius_step_m,
            )

    origin_candidates = _find_nearby_stops(network, origin_lat, origin_lon, max_radius_m)
    destination_candidates = _find_nearby_stops(network, destination_lat, destination_lon, max_radius_m)
    transfer_options = _find_one_transfer_options(network, origin_candidates, destination_candidates)
    if transfer_options:
        best = min(transfer_options, key=_transfer_option_sort_key)
        return _success_payload(
            origin_lat_lon=origin_lat_lon,
            destination_lat_lon=destination_lat_lon,
            strategy="one_transfer",
            radius_used_m=max_radius_m,
            selected=best,
            search_steps=search_steps,
            initial_radius_m=initial_radius_m,
            max_radius_m=max_radius_m,
            radius_step_m=radius_step_m,
        )

    return {
        "ok": False,
        "message": "No direct route within the walking radius limits and no one-transfer fallback found.",
        "query": {
            "origin": {"lat": origin_lat, "lon": origin_lon},
            "destination": {"lat": destination_lat, "lon": destination_lon},
            "initial_radius_m": initial_radius_m,
            "max_radius_m": max_radius_m,
            "radius_step_m": radius_step_m,
        },
        "search_steps": search_steps,
        "origin_candidate_count_at_max_radius": len(origin_candidates),
        "destination_candidate_count_at_max_radius": len(destination_candidates),
    }


def _radius_sequence(initial_radius_m: int, max_radius_m: int, radius_step_m: int) -> list[int]:
    if initial_radius_m <= 0 or max_radius_m <= 0 or radius_step_m <= 0:
        raise ValueError("Radius parameters must be positive integers.")
    radii = []
    radius = initial_radius_m
    while radius < max_radius_m:
        radii.append(radius)
        radius += radius_step_m
    if not radii or radii[-1] != max_radius_m:
        radii.append(max_radius_m)
    return radii


def resolve_poi(pois_data: dict[str, Any], query: str) -> dict[str, Any]:
    normalized_query = normalize_text(query)
    if not normalized_query:
        raise PoiResolutionError(query, "missing_query", "Missing POI query.")

    scored = []
    for poi in pois_data.get("pois", []):
        search_text = normalize_text(f"{poi.get('name', '')} {poi.get('category', '')} {poi.get('id', '')}")
        score = _score_match(normalized_query, search_text)
        if score is None:
            continue
        scored.append((score, poi))

    scored.sort(key=lambda item: item[0])
    matches = [item[1] for item in scored[:5]]
    if not matches:
        raise PoiResolutionError(
            query,
            "not_found",
            f"No POI matches found for '{query}' in the local POI catalog.",
        )
    if len(matches) == 1 or normalize_text(matches[0].get("name", "")) == normalized_query:
        return matches[0]

    options = ", ".join(f"{poi['name']} [{poi['id']}]" for poi in matches)
    raise PoiResolutionError(
        query,
        "ambiguous",
        f"Ambiguous POI '{query}'. Possible matches: {options}.",
        candidates=matches,
    )


def _resolve_route_endpoint(
    *,
    role: str,
    query: str | None,
    position: tuple[float, float] | None,
    pois_data: dict[str, Any],
) -> dict[str, Any]:
    if position is not None:
        lat, lon = position
        payload = {
            "ok": True,
            "role": role,
            "source": "provided_coordinates",
            "position": (lat, lon),
        }
        if _has_text(query):
            payload["label"] = query
        return payload

    if not _has_text(query):
        return {
            "ok": False,
            "status": "needs_user_input",
            "needs_user_input": True,
            "missing_fields": [role],
            "message": f"Missing {role}. Ask the user to specify it before routing.",
            "suggested_next_step": f"Ask the user for the {role} place.",
        }

    try:
        poi = resolve_poi(pois_data, query)
    except PoiResolutionError as exc:
        payload = {
            "ok": False,
            "status": "needs_clarification" if exc.reason == "ambiguous" else "needs_semantic_resolution",
            "reason": exc.reason,
            "role": role,
            "query": query,
            "message": str(exc),
            "needs_clarification": exc.reason == "ambiguous",
            "needs_semantic_resolution": exc.reason == "not_found",
        }
        if exc.reason == "not_found":
            payload["suggested_next_step"] = (
                f"Resolve the {role} POI to coordinates outside the local catalog and rerun with --{role}-lat/--{role}-lon."
            )
        if exc.candidates:
            payload["candidate_pois"] = exc.candidates
        return payload

    return {
        "ok": True,
        "role": role,
        "source": "local_poi_catalog",
        "position": (poi["position"]["lat"], poi["position"]["lon"]),
        "poi": poi,
    }


def _build_network(json_data: dict[str, Any]) -> dict[str, Any]:
    if "stops_by_id" in json_data:
        if "lines_by_id" in json_data and _looks_like_reference_data(json_data):
            return _build_network_from_reference(json_data)
        return _build_network_from_snapshot(json_data)
    if "stops" in json_data and "lines_by_id" in json_data:
        return _build_network_from_reference(json_data)
    raise ValueError("Unsupported transit JSON format.")


def _looks_like_reference_data(json_data: dict[str, Any]) -> bool:
    sample_line = next(iter(json_data.get("lines_by_id", {}).values()), None)
    return bool(sample_line and "route_variants" in sample_line)


def _build_network_from_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    normalized_stops = {}
    line_to_stop_ids: dict[str, set[str]] = {}
    for stop_id, stop in snapshot.get("stops_by_id", {}).items():
        sid = str(stop_id)
        normalized_stops[sid] = {
            "id": sid,
            "name": stop.get("name", ""),
            "position": dict(stop.get("position", {})),
            "line_ids": [str(line_id) for line_id in stop.get("line_ids", [])],
        }
        for line_id in stop.get("line_ids", []):
            line_to_stop_ids.setdefault(str(line_id), set()).add(sid)

    normalized_lines = {}
    for line_id, line in snapshot.get("lines_by_id", {}).items():
        lid = str(line_id)
        normalized_lines[lid] = {
            "line_id": lid,
            "line": line.get("commercial_name", ""),
            "origin_name": line.get("origin_name", ""),
            "destination_name": line.get("destination_name", ""),
            "route_variants": [
                {
                    "route_id": str(route_id),
                    "kind": snapshot.get("routes_by_id", {}).get(str(route_id), {}).get("kind", ""),
                    "route_index": snapshot.get("routes_by_id", {}).get(str(route_id), {}).get("route_index"),
                    "stop_ids": [str(stop_id) for stop_id in snapshot.get("routes_by_id", {}).get(str(route_id), {}).get("stop_ids", [])],
                }
                for route_id in line.get("route_ids", [])
            ],
        }

    return {
        "stops_by_id": normalized_stops,
        "lines_by_id": normalized_lines,
        "line_to_stop_ids": line_to_stop_ids,
    }


def _build_network_from_reference(reference: dict[str, Any]) -> dict[str, Any]:
    normalized_stops = {}
    line_to_stop_ids: dict[str, set[str]] = {}
    for stop_id, stop in reference.get("stops_by_id", {}).items():
        sid = str(stop_id)
        line_ids = [str(line["line_id"]) for line in stop.get("lines", [])]
        normalized_stops[sid] = {
            "id": sid,
            "name": stop.get("name", ""),
            "position": dict(stop.get("position", {})),
            "line_ids": line_ids,
        }
        for line_id in line_ids:
            line_to_stop_ids.setdefault(line_id, set()).add(sid)

    normalized_lines = {}
    for line_id, line in reference.get("lines_by_id", {}).items():
        lid = str(line_id)
        normalized_lines[lid] = {
            "line_id": lid,
            "line": line.get("line", ""),
            "origin_name": line.get("origin_name", ""),
            "destination_name": line.get("destination_name", ""),
            "route_variants": [
                {
                    "route_id": str(route.get("route_id", "")),
                    "kind": route.get("kind", ""),
                    "route_index": route.get("route_index"),
                    "stop_ids": [str(stop_id) for stop_id in route.get("stop_ids", [])],
                }
                for route in line.get("route_variants", [])
            ],
        }
    return {
        "stops_by_id": normalized_stops,
        "lines_by_id": normalized_lines,
        "line_to_stop_ids": line_to_stop_ids,
    }


def _find_nearby_stops(network: dict[str, Any], lat: float, lon: float, radius_m: int) -> list[dict[str, Any]]:
    candidates = []
    for stop in network["stops_by_id"].values():
        position = stop.get("position", {})
        stop_lat = position.get("lat")
        stop_lon = position.get("lon")
        if stop_lat is None or stop_lon is None:
            continue
        distance_m = haversine_distance_m(lat, lon, float(stop_lat), float(stop_lon))
        if distance_m <= radius_m:
            candidates.append(
                {
                    "distance_m": distance_m,
                    "stop": stop,
                }
            )
    candidates.sort(key=lambda item: (item["distance_m"], item["stop"]["name"], item["stop"]["id"]))
    return candidates


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1_rad = radians(lat1)
    lat2_rad = radians(lat2)
    delta_lat = radians(lat2 - lat1)
    delta_lon = radians(lon2 - lon1)
    arc = sin(delta_lat / 2) ** 2 + cos(lat1_rad) * cos(lat2_rad) * sin(delta_lon / 2) ** 2
    return 2 * 6371000 * atan2(sqrt(arc), sqrt(1 - arc))


def _find_direct_options(
    network: dict[str, Any],
    origin_candidates: list[dict[str, Any]],
    destination_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    options = []
    for origin in origin_candidates:
        for destination in destination_candidates:
            for line_id in sorted(set(origin["stop"]["line_ids"]) & set(destination["stop"]["line_ids"])):
                for segment in _find_line_segments(network, origin["stop"]["id"], destination["stop"]["id"], line_id):
                    options.append(
                        {
                            "transfer_count": 0,
                            "walking_distance_m": origin["distance_m"] + destination["distance_m"],
                            "origin_stop": origin,
                            "destination_stop": destination,
                            "line": _output_line(network, line_id),
                            "segment": segment,
                        }
                    )
    return options


def _find_one_transfer_options(
    network: dict[str, Any],
    origin_candidates: list[dict[str, Any]],
    destination_candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    options = []
    for origin in origin_candidates:
        for destination in destination_candidates:
            for origin_line_id in origin["stop"]["line_ids"]:
                for destination_line_id in destination["stop"]["line_ids"]:
                    if origin_line_id == destination_line_id:
                        continue
                    shared_stop_ids = network["line_to_stop_ids"].get(origin_line_id, set()) & network["line_to_stop_ids"].get(
                        destination_line_id, set()
                    )
                    for transfer_stop_id in sorted(shared_stop_ids):
                        if transfer_stop_id in {origin["stop"]["id"], destination["stop"]["id"]}:
                            continue
                        first_segments = _find_line_segments(network, origin["stop"]["id"], transfer_stop_id, origin_line_id)
                        second_segments = _find_line_segments(network, transfer_stop_id, destination["stop"]["id"], destination_line_id)
                        for first in first_segments:
                            for second in second_segments:
                                options.append(
                                    {
                                        "transfer_count": 1,
                                        "walking_distance_m": origin["distance_m"] + destination["distance_m"],
                                        "origin_stop": origin,
                                        "destination_stop": destination,
                                        "first_leg": {
                                            "line": _output_line(network, origin_line_id),
                                            "segment": first,
                                        },
                                        "transfer_stop": _format_stop(network, transfer_stop_id),
                                        "second_leg": {
                                            "line": _output_line(network, destination_line_id),
                                            "segment": second,
                                        },
                                    }
                                )
    return options


def _find_line_segments(network: dict[str, Any], from_stop_id: str, to_stop_id: str, line_id: str) -> list[dict[str, Any]]:
    segments = []
    for route in network["lines_by_id"].get(line_id, {}).get("route_variants", []):
        stop_ids = route.get("stop_ids", [])
        if from_stop_id not in stop_ids or to_stop_id not in stop_ids:
            continue
        from_index = stop_ids.index(from_stop_id)
        to_index = stop_ids.index(to_stop_id)
        if from_index >= to_index:
            continue
        segments.append(
            {
                "route_id": route.get("route_id", ""),
                "kind": route.get("kind", ""),
                "route_index": route.get("route_index"),
                "from_index": from_index,
                "to_index": to_index,
                "stop_count": to_index - from_index,
            }
        )
    return segments


def _success_payload(
    *,
    origin_lat_lon: tuple[float, float],
    destination_lat_lon: tuple[float, float],
    strategy: str,
    radius_used_m: int,
    selected: dict[str, Any],
    search_steps: list[dict[str, Any]],
    initial_radius_m: int,
    max_radius_m: int,
    radius_step_m: int,
) -> dict[str, Any]:
    payload = {
        "ok": True,
        "strategy": strategy,
        "transfer_count": selected["transfer_count"],
        "radius_used_m": radius_used_m,
        "walking_distance_m": round(selected["walking_distance_m"], 1),
        "query": {
            "origin": {"lat": origin_lat_lon[0], "lon": origin_lat_lon[1]},
            "destination": {"lat": destination_lat_lon[0], "lon": destination_lat_lon[1]},
            "initial_radius_m": initial_radius_m,
            "max_radius_m": max_radius_m,
            "radius_step_m": radius_step_m,
        },
        "origin_stop": _candidate_payload(selected["origin_stop"]),
        "destination_stop": _candidate_payload(selected["destination_stop"]),
        "search_steps": search_steps,
    }
    if strategy == "direct":
        payload["line"] = selected["line"]
        payload["segment"] = selected["segment"]
    else:
        payload["first_leg"] = selected["first_leg"]
        payload["transfer_stop"] = selected["transfer_stop"]
        payload["second_leg"] = selected["second_leg"]
    return payload


def _candidate_payload(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "distance_m": round(candidate["distance_m"], 1),
        "stop": candidate["stop"],
    }


def _format_stop(network: dict[str, Any], stop_id: str) -> dict[str, Any]:
    return dict(network["stops_by_id"][stop_id])


def _format_line(network: dict[str, Any], line_id: str) -> dict[str, Any]:
    return dict(network["lines_by_id"][line_id])


def _output_line(network: dict[str, Any], line_id: str) -> dict[str, Any]:
    line = network["lines_by_id"][line_id]
    return {
        "line_id": line["line_id"],
        "line": line["line"],
        "origin_name": line.get("origin_name", ""),
        "destination_name": line.get("destination_name", ""),
    }


def _direct_option_sort_key(option: dict[str, Any]) -> tuple[float, float, int, str, str]:
    return (
        option["walking_distance_m"],
        max(option["origin_stop"]["distance_m"], option["destination_stop"]["distance_m"]),
        option["segment"]["stop_count"],
        option["line"]["line"],
        option["segment"]["route_id"],
    )


def _transfer_option_sort_key(option: dict[str, Any]) -> tuple[float, int, int, str, str, str]:
    return (
        option["walking_distance_m"],
        option["first_leg"]["segment"]["stop_count"] + option["second_leg"]["segment"]["stop_count"],
        max(option["origin_stop"]["distance_m"], option["destination_stop"]["distance_m"]),
        option["first_leg"]["line"]["line"],
        option["second_leg"]["line"]["line"],
        option["transfer_stop"]["id"],
    )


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


def _resolution_payload(resolution: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "source": resolution["source"],
        "position": {
            "lat": resolution["position"][0],
            "lon": resolution["position"][1],
        },
    }
    if "label" in resolution:
        payload["label"] = resolution["label"]
    if "poi" in resolution:
        payload["poi"] = resolution["poi"]
    return payload


def _missing_fields_message(missing_fields: list[str]) -> str:
    if missing_fields == ["origin"]:
        return "Missing origin. Ask the user where they are starting from before routing."
    if missing_fields == ["destination"]:
        return "Missing destination. Ask the user where they want to go before routing."
    return "Missing origin and destination. Ask the user for both before routing."


def _has_text(value: str | None) -> bool:
    return bool(value and value.strip())

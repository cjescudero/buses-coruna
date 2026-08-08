from __future__ import annotations

from typing import Any

from .common import normalize_text
from .static_queries import find_stops, stop_lines

DIRECTION_KINDS = {"ida", "vuelta"}


def plan_stop_times_query(index: dict[str, Any], stop_query: str, direction: str | None = None) -> dict[str, Any]:
    normalized_query = normalize_text(stop_query)
    if not normalized_query:
        return {
            "ok": False,
            "needs_clarification": False,
            "message": "Missing stop or street query.",
            "query": {"stop_query": stop_query, "direction": direction},
        }

    if normalized_query.isdigit() and normalized_query in index["stops_by_id"]:
        candidate = _build_stop_candidate(index, index["stops_by_id"][normalized_query], direction)
        return _plan_for_candidate(index, candidate, stop_query, direction)

    exact_stop_matches = _exact_stop_matches(index, normalized_query)
    if exact_stop_matches:
        if len(exact_stop_matches) > 1:
            return _clarification(
                stop_query=stop_query,
                direction=direction,
                message=f"Several stops match '{stop_query}' exactly. Pick one stop.",
                candidate_stops=[_build_stop_candidate(index, stop, direction) for stop in exact_stop_matches],
            )
        return _plan_for_candidate(index, _build_stop_candidate(index, exact_stop_matches[0], direction), stop_query, direction)

    street_matches = _find_street_matches(index, normalized_query)
    if not street_matches:
        fallback_stop_matches = find_stops(index, name=stop_query, limit=8)["matches"]
        return {
            "ok": False,
            "needs_clarification": False,
            "message": f"No stop or street matches found for '{stop_query}'.",
            "query": {"stop_query": stop_query, "direction": direction},
            "candidate_stops": [_build_stop_candidate(index, stop, direction) for stop in fallback_stop_matches],
        }

    if len(street_matches) > 1:
        return {
            "ok": False,
            "needs_clarification": True,
            "message": f"'{stop_query}' matches multiple streets or stop groups. Pick one.",
            "query": {"stop_query": stop_query, "direction": direction},
            "candidate_streets": street_matches,
        }

    street = street_matches[0]
    candidates = [_build_stop_candidate(index, index["stops_by_id"][stop_id], direction) for stop_id in street["stop_ids"]]
    candidates.sort(key=lambda candidate: normalize_text(candidate["stop"]["name"]))

    if not direction:
        if len(candidates) == 1:
            return _success(stop_query, direction, street, candidates[0])
        return _clarification(
            stop_query=stop_query,
            direction=direction,
            message=f"'{street['name']}' has multiple stops. Pick the exact stop.",
            candidate_stops=candidates,
            street=street,
        )

    supported = [candidate for candidate in candidates if candidate["supports_requested_direction"]]
    resolvable = [candidate for candidate in supported if candidate["fully_resolvable"]]

    if len(resolvable) == 1:
        return _success(stop_query, direction, street, resolvable[0])
    if len(resolvable) > 1:
        return _clarification(
            stop_query=stop_query,
            direction=direction,
            message=f"'{street['name']}' has multiple stops for direction '{direction}'. Pick the exact stop.",
            candidate_stops=resolvable,
            street=street,
        )
    if len(supported) == 1:
        candidate = supported[0]
        return _clarification(
            stop_query=stop_query,
            direction=direction,
            message=(
                f"'{candidate['stop']['name']}' mixes '{direction}' with the opposite direction for some lines, "
                "so live arrivals cannot be filtered safely by direction alone."
            ),
            candidate_stops=[candidate],
            street=street,
        )
    if len(supported) > 1:
        return _clarification(
            stop_query=stop_query,
            direction=direction,
            message=(
                f"'{street['name']}' has several stops related to direction '{direction}', "
                "but none can be isolated safely from live arrivals."
            ),
            candidate_stops=supported,
            street=street,
        )

    return {
        "ok": False,
        "needs_clarification": False,
        "message": f"No stop on '{street['name']}' serves direction '{direction}'.",
        "query": {"stop_query": stop_query, "direction": direction},
        "street": street,
        "candidate_stops": candidates,
    }


def _plan_for_candidate(index: dict[str, Any], candidate: dict[str, Any], stop_query: str, direction: str | None) -> dict[str, Any]:
    street = {
        "name": _street_name(candidate["stop"]["name"]),
        "normalized_name": normalize_text(_street_name(candidate["stop"]["name"])),
        "stop_count": 1,
        "stop_ids": [candidate["stop"]["id"]],
    }
    if not direction:
        return _success(stop_query, direction, street, candidate)
    if candidate["fully_resolvable"]:
        return _success(stop_query, direction, street, candidate)
    if candidate["supports_requested_direction"]:
        return _clarification(
            stop_query=stop_query,
            direction=direction,
            message=(
                f"'{candidate['stop']['name']}' serves '{direction}', but some lines also use the opposite direction "
                "at the same stop. Pick a more specific stop if you want direction-filtered arrivals."
            ),
            candidate_stops=[candidate],
            street=street,
        )
    return {
        "ok": False,
        "needs_clarification": False,
        "message": f"'{candidate['stop']['name']}' does not serve direction '{direction}'.",
        "query": {"stop_query": stop_query, "direction": direction},
        "street": street,
        "candidate_stops": [candidate],
    }


def _success(stop_query: str, direction: str | None, street: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    selected_lines = candidate["requested_direction_lines"] if direction else candidate["line_summaries"]
    return {
        "ok": True,
        "needs_clarification": False,
        "message": None,
        "query": {"stop_query": stop_query, "direction": direction},
        "street": street,
        "selected_stop": candidate["stop"],
        "selected_lines": selected_lines,
        "line_ids": [line["line_id"] for line in selected_lines],
        "candidate_stops": [candidate],
    }


def _clarification(
    stop_query: str,
    direction: str | None,
    message: str,
    candidate_stops: list[dict[str, Any]] | None = None,
    street: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": False,
        "needs_clarification": True,
        "message": message,
        "query": {"stop_query": stop_query, "direction": direction},
    }
    if street:
        payload["street"] = street
    if candidate_stops is not None:
        payload["candidate_stops"] = candidate_stops
    return payload


def _exact_stop_matches(index: dict[str, Any], normalized_query: str) -> list[dict[str, Any]]:
    matches = find_stops(index, name=normalized_query, limit=12)["matches"]
    return [match for match in matches if normalize_text(match["name"]) == normalized_query]


def _find_street_matches(index: dict[str, Any], normalized_query: str, limit: int = 8) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for stop in index["stop_records"]:
        street_name = _street_name(stop.get("name", ""))
        street_key = normalize_text(street_name)
        if not street_key:
            continue
        group = groups.setdefault(
            street_key,
            {
                "name": street_name,
                "normalized_name": street_key,
                "stop_count": 0,
                "stop_ids": [],
            },
        )
        group["stop_count"] += 1
        group["stop_ids"].append(stop["id"])

    scored = []
    for street in groups.values():
        score = _score_match(normalized_query, street["normalized_name"])
        if score is None:
            continue
        scored.append((score, street))

    scored.sort(key=lambda item: item[0])
    return [item[1] for item in scored[:limit]]


def _build_stop_candidate(index: dict[str, Any], stop: dict[str, Any], direction: str | None) -> dict[str, Any]:
    stop_payload = stop if "line_ids" in stop else index["stops_by_id"][stop["id"]]
    line_data = stop_lines(index, stop_payload["id"])

    line_summaries = []
    requested_direction_lines = []
    opposite_direction = {"ida": "vuelta", "vuelta": "ida"}.get(direction)

    for line in line_data["lines"]:
        kinds = sorted({route["kind"] for route in line.get("serving_routes", [])})
        directions = [kind for kind in kinds if kind in DIRECTION_KINDS]
        summary = {
            "line_id": line["id"],
            "commercial_name": line["commercial_name"],
            "origin_name": line.get("origin_name", ""),
            "destination_name": line.get("destination_name", ""),
            "directions": directions,
            "route_kinds": kinds,
        }
        line_summaries.append(summary)

        if direction and direction in directions and opposite_direction not in directions:
            requested_direction_lines.append(summary)

    supports_requested_direction = False
    fully_resolvable = False
    mixed_direction_line_ids: list[str] = []

    if direction:
        supports_requested_direction = False
        for summary in line_summaries:
            directions = summary["directions"]
            if direction not in directions:
                continue
            supports_requested_direction = True
            if opposite_direction in directions:
                mixed_direction_line_ids.append(summary["line_id"])
        fully_resolvable = supports_requested_direction and not mixed_direction_line_ids

    return {
        "stop": {
            "id": stop_payload["id"],
            "name": stop_payload["name"],
            "line_ids": stop_payload.get("line_ids", []),
            "position": stop_payload.get("position", {}),
        },
        "street_name": _street_name(stop_payload["name"]),
        "line_summaries": sorted(line_summaries, key=lambda line: (line["commercial_name"], line["line_id"])),
        "requested_direction_lines": sorted(
            requested_direction_lines,
            key=lambda line: (line["commercial_name"], line["line_id"]),
        ),
        "mixed_direction_line_ids": sorted(mixed_direction_line_ids),
        "supports_requested_direction": supports_requested_direction,
        "fully_resolvable": fully_resolvable,
    }


def _street_name(stop_name: str) -> str:
    return stop_name.split(",", 1)[0].strip()


def _score_match(query: str, search_text: str) -> tuple[int, int, str] | None:
    if search_text == query:
        return (0, 0, search_text)
    if search_text.startswith(query):
        return (1, len(search_text), search_text)
    if query in search_text:
        return (2, len(search_text), search_text)
    query_terms = query.split()
    if query_terms and all(term in search_text for term in query_terms):
        return (3, len(search_text), search_text)
    return None

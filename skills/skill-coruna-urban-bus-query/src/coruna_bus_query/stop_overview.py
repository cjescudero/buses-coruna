from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .intent_queries import plan_stop_times_query
from .static_queries import stop_lines


def build_stop_overview(
    index: dict[str, Any],
    stop_id: str,
    arrivals: dict[str, Any] | None = None,
    arrivals_error: str | None = None,
) -> dict[str, Any]:
    static_result = stop_lines(index, stop_id)
    arrivals_by_line_id = _arrivals_by_line_id(arrivals)
    requested_at = _arrival_request_time(arrivals)

    merged_lines = []
    next_arrivals = []
    for line in static_result.get("lines", []):
        live_line = arrivals_by_line_id.get(str(line["id"]), {"buses": []})
        buses = sorted(
            live_line.get("buses", []),
            key=lambda bus: (
                bus.get("eta_minutes") is None,
                bus.get("eta_minutes") if bus.get("eta_minutes") is not None else 999999,
                bus.get("distance_meters") if bus.get("distance_meters") is not None else 999999,
                bus.get("bus_id", ""),
            ),
        )
        merged_line = dict(line)
        merged_line["buses"] = buses
        merged_line["next_eta_minutes"] = _next_eta_minutes(buses)
        merged_line["next_arrival"] = _next_arrival(line, buses, requested_at)
        if merged_line["next_arrival"] is not None:
            next_arrivals.append(merged_line["next_arrival"])
        merged_lines.append(merged_line)

    payload = {
        "ok": True,
        "stop": static_result["stop"],
        "lines": merged_lines,
        "next_arrivals": sorted(next_arrivals, key=_next_arrival_sort_key),
        "arrivals_available": arrivals is not None and arrivals_error is None,
    }
    if arrivals is not None:
        payload["arrivals_stop_id"] = arrivals.get("stop_id")
    if arrivals_error:
        payload["arrivals_message"] = arrivals_error
    return payload


def build_stop_intent(
    index: dict[str, Any],
    *,
    stop_id: str | None = None,
    stop_query: str | None = None,
    direction: str | None = None,
    arrivals: dict[str, Any] | None = None,
    arrivals_error: str | None = None,
) -> dict[str, Any]:
    if stop_id:
        overview = build_stop_overview(index, stop_id, arrivals=arrivals, arrivals_error=arrivals_error)
        overview["query"] = {"stop_id": stop_id, "stop_query": stop_query, "direction": direction}
        overview["resolution"] = {
            "ok": True,
            "selected_stop": overview["stop"],
            "selected_lines": _selected_lines_from_overview(overview["lines"]),
            "line_ids": [line["id"] for line in overview["lines"]],
        }
        return overview

    plan = plan_stop_times_query(index, stop_query=stop_query or "", direction=direction)
    if not plan.get("ok"):
        return plan

    overview = build_stop_overview(index, plan["selected_stop"]["id"], arrivals=arrivals, arrivals_error=arrivals_error)
    line_ids = set(plan.get("line_ids", []))
    if line_ids:
        overview["lines"] = [line for line in overview["lines"] if line["id"] in line_ids]
    overview["query"] = {"stop_id": None, "stop_query": stop_query, "direction": direction}
    overview["resolution"] = plan
    return overview


def _arrivals_by_line_id(arrivals: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not arrivals:
        return {}
    return {str(line.get("line_id")): line for line in arrivals.get("lines", [])}


def _next_eta_minutes(buses: list[dict[str, Any]]) -> int | None:
    etas = [bus.get("eta_minutes") for bus in buses if bus.get("eta_minutes") is not None]
    return min(etas) if etas else None


def _next_arrival(line: dict[str, Any], buses: list[dict[str, Any]], requested_at: datetime | None) -> dict[str, Any] | None:
    if not buses:
        return None
    bus = buses[0]
    eta_minutes = bus.get("eta_minutes")
    arrival_time = _arrival_time(requested_at, eta_minutes)
    return {
        "line": line.get("commercial_name", ""),
        "line_id": line["id"],
        "eta_minutes": eta_minutes,
        "arrival_time": arrival_time.strftime("%H:%M") if arrival_time else None,
        "bus_id": bus.get("bus_id"),
        "distance_meters": bus.get("distance_meters"),
        "last_stop_id": bus.get("last_stop_id"),
        "status": bus.get("status"),
    }


def _arrival_request_time(arrivals: dict[str, Any] | None) -> datetime | None:
    timestamp = (arrivals or {}).get("raw", {}).get("fecha_peticion")
    if not timestamp:
        return None
    try:
        return datetime.strptime(str(timestamp), "%Y%m%d%H%M%S")
    except ValueError:
        return None


def _arrival_time(requested_at: datetime | None, eta_minutes: int | None) -> datetime | None:
    if requested_at is None or eta_minutes is None:
        return None
    return requested_at + timedelta(minutes=eta_minutes)


def _next_arrival_sort_key(arrival: dict[str, Any]) -> tuple[bool, int, str]:
    eta_minutes = arrival.get("eta_minutes")
    return (eta_minutes is None, eta_minutes if eta_minutes is not None else 999999, arrival.get("line", ""))


def _selected_lines_from_overview(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    selected = []
    for line in lines:
        selected.append(
            {
                "line_id": line["id"],
                "commercial_name": line.get("commercial_name", ""),
                "origin_name": line.get("origin_name", ""),
                "destination_name": line.get("destination_name", ""),
                "directions": sorted(
                    {
                        route.get("kind")
                        for route in line.get("serving_routes", [])
                        if route.get("kind") in {"ida", "vuelta"}
                    }
                ),
                "route_kinds": sorted({route.get("kind") for route in line.get("serving_routes", []) if route.get("kind")}),
            }
        )
    return selected

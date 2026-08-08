#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.api_client import ApiClientError, ITranviasApiClient
from coruna_bus_query.intent_queries import plan_stop_times_query
from coruna_bus_query.static_queries import load_index, resolve_stop
from coruna_bus_query.stop_overview import build_stop_intent, build_stop_overview


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Query live A Coruña bus data.")
    parser.add_argument("--base-url", default="https://itranvias.com/queryitr_v3.php")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--request-profile", choices=["auto", "default", "browser"], default="auto")
    parser.add_argument("--retry-403", type=int, default=2)
    parser.add_argument("--disable-http-fallback", action="store_true")
    subparsers = parser.add_subparsers(dest="command", required=True)

    stop_times = subparsers.add_parser("stop-times")
    stop_times.add_argument("--stop-id", required=True)

    stop_overview = subparsers.add_parser("stop-overview")
    stop_overview.add_argument("--stop-id")
    stop_overview.add_argument("--stop-name")
    stop_overview.add_argument(
        "--snapshot",
        default=str(SKILL_ROOT / "data" / "static_snapshot.json"),
    )

    stop_intent = subparsers.add_parser("stop-intent")
    stop_intent.add_argument("--stop-id")
    stop_intent.add_argument("--stop-query")
    stop_intent.add_argument("--direction", choices=["ida", "vuelta"])
    stop_intent.add_argument(
        "--snapshot",
        default=str(SKILL_ROOT / "data" / "static_snapshot.json"),
    )

    intent_stop_times = subparsers.add_parser("intent-stop-times")
    intent_stop_times.add_argument("--stop-query", required=True)
    intent_stop_times.add_argument("--direction", choices=["ida", "vuelta"])
    intent_stop_times.add_argument(
        "--snapshot",
        default=str(SKILL_ROOT / "data" / "static_snapshot.json"),
    )

    line_buses = subparsers.add_parser("line-buses")
    line_buses.add_argument("--line-id", required=True)

    line_map = subparsers.add_parser("line-map")
    line_map.add_argument("--line-id", required=True)
    line_map.add_argument("--show", choices=["buses", "stops", "route"], required=True)

    departures = subparsers.add_parser("departures")
    departures.add_argument("--line-id", required=True)
    departures.add_argument("--date", default=date.today().isoformat())
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    client = ITranviasApiClient(
        base_url=args.base_url,
        timeout=args.timeout,
        request_profile=args.request_profile,
        retry_403=max(0, int(args.retry_403)),
        allow_http_fallback=not args.disable_http_fallback,
    )

    if args.command == "stop-times":
        try:
            result = client.get_stop_times(args.stop_id)
        except ApiClientError as exc:
            print(json.dumps(_api_error_payload(str(exc)), ensure_ascii=False, indent=2))
            return 2
    elif args.command == "stop-intent":
        index = load_index(args.snapshot)
        if not args.stop_id and not args.stop_query:
            print(
                json.dumps(
                    {"ok": False, "message": "Provide either --stop-id or --stop-query for stop-intent."},
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 2
        resolved_stop_id = args.stop_id
        if not resolved_stop_id and args.stop_query:
            plan = plan_stop_times_query(index, stop_query=args.stop_query, direction=args.direction)
            if not plan.get("ok"):
                print(json.dumps(plan, ensure_ascii=False, indent=2))
                return 0
            resolved_stop_id = plan["selected_stop"]["id"]
        try:
            arrivals = client.get_stop_times(resolved_stop_id)
            result = build_stop_intent(
                index,
                stop_id=args.stop_id,
                stop_query=args.stop_query,
                direction=args.direction,
                arrivals=arrivals,
            )
        except ApiClientError as exc:
            result = build_stop_intent(
                index,
                stop_id=args.stop_id,
                stop_query=args.stop_query,
                direction=args.direction,
                arrivals_error=str(exc),
            )
    elif args.command == "stop-overview":
        index = load_index(args.snapshot)
        stop = resolve_stop(index, args.stop_id or args.stop_name)
        try:
            arrivals = client.get_stop_times(stop["id"])
            result = build_stop_overview(index, stop["id"], arrivals=arrivals)
        except ApiClientError as exc:
            result = build_stop_overview(index, stop["id"], arrivals_error=str(exc))
    elif args.command == "intent-stop-times":
        index = load_index(args.snapshot)
        plan = plan_stop_times_query(index, stop_query=args.stop_query, direction=args.direction)
        if not plan.get("ok"):
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return 0
        try:
            arrivals = client.get_stop_times(plan["selected_stop"]["id"])
        except ApiClientError as exc:
            print(json.dumps(_intent_stop_times_fallback(plan, str(exc)), ensure_ascii=False, indent=2))
            return 0
        result = {
            "ok": True,
            "query": plan["query"],
            "resolution": plan,
            "arrivals": _filter_stop_times(index, arrivals, plan["line_ids"]),
        }
    elif args.command == "line-buses":
        try:
            result = client.get_line_buses(args.line_id)
        except ApiClientError as exc:
            print(json.dumps(_api_error_payload(str(exc)), ensure_ascii=False, indent=2))
            return 2
    elif args.command == "line-map":
        try:
            result = client.get_line_map(args.line_id, args.show)
        except ApiClientError as exc:
            print(json.dumps(_api_error_payload(str(exc)), ensure_ascii=False, indent=2))
            return 2
    else:
        try:
            result = client.get_departures(args.line_id, date.fromisoformat(args.date))
        except ApiClientError as exc:
            print(json.dumps(_api_error_payload(str(exc)), ensure_ascii=False, indent=2))
            return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _filter_stop_times(index: dict[str, Any], arrivals: dict[str, Any], line_ids: list[str]) -> dict[str, Any]:
    allowed_line_ids = set(line_ids)
    filtered_lines = []

    for line in arrivals.get("lines", []):
        line_id = str(line.get("line_id"))
        if allowed_line_ids and line_id not in allowed_line_ids:
            continue
        line_info = index["lines_by_id"].get(line_id, {})
        filtered_lines.append(
            {
                "line_id": line_id,
                "commercial_name": line_info.get("commercial_name", ""),
                "origin_name": line_info.get("origin_name", ""),
                "destination_name": line_info.get("destination_name", ""),
                "buses": line.get("buses", []),
            }
        )

    return {
        "stop_id": arrivals.get("stop_id"),
        "lines": filtered_lines,
        "raw": arrivals.get("raw"),
    }


def _api_error_payload(message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "arrivals_available": False,
        "message": message,
    }


def _intent_stop_times_fallback(plan: dict[str, Any], message: str) -> dict[str, Any]:
    return {
        "ok": False,
        "arrivals_available": False,
        "message": message,
        "query": plan["query"],
        "resolution": plan,
        "static_result": {
            "selected_stop": plan.get("selected_stop"),
            "selected_lines": plan.get("selected_lines", []),
        },
    }


if __name__ == "__main__":
    raise SystemExit(main())

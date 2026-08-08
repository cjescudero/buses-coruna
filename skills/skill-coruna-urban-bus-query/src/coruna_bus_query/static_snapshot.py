from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import coerce_str, route_kind_from_index

STATIC_QUERY_PATH = "https://itranvias.com/queryitr_v3.php"


def build_static_dato(language: str = "gl") -> str:
    return f"20160101T000000_{language}_0_20160101T000000"


def _normalize_stop(stop: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": coerce_str(stop.get("id")),
        "line_ids": [coerce_str(line_id) for line_id in stop.get("enlaces", [])],
        "name": stop.get("nombre", ""),
        "position": {
            "lat": stop.get("posy"),
            "lon": stop.get("posx"),
        },
    }


def _normalize_line(line: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    line_id = coerce_str(line.get("id"))
    routes: list[dict[str, Any]] = []

    for route_index, route in enumerate(line.get("rutas", [])):
        routes.append(
            {
                "destination_name": route.get("nombre_dest", ""),
                "id": coerce_str(route.get("ruta")),
                "kind": route_kind_from_index(route_index),
                "line_id": line_id,
                "origin_name": route.get("nombre_orig", ""),
                "route_index": route_index,
                "stop_ids": [coerce_str(stop_id) for stop_id in route.get("paradas", [])],
            }
        )

    normalized_line = {
        "color": f"#{line.get('color', '')}" if line.get("color") else "",
        "commercial_name": line.get("lin_comer", ""),
        "destination_name": line.get("nombre_dest", ""),
        "id": line_id,
        "origin_name": line.get("nombre_orig", ""),
        "route_ids": [route["id"] for route in routes],
    }
    return normalized_line, routes


def normalize_static_payload(payload: dict[str, Any], source_url: str = STATIC_QUERY_PATH) -> dict[str, Any]:
    actualizacion = payload.get("iTranvias", {}).get("actualizacion", {})

    stops_by_id = {
        stop["id"]: stop
        for stop in (_normalize_stop(raw_stop) for raw_stop in actualizacion.get("paradas", []))
    }

    lines_by_id: dict[str, dict[str, Any]] = {}
    routes_by_id: dict[str, dict[str, Any]] = {}
    for raw_line in actualizacion.get("lineas", []):
        line, routes = _normalize_line(raw_line)
        lines_by_id[line["id"]] = line
        for route in routes:
            routes_by_id[route["id"]] = route

    precios = actualizacion.get("precios") or {}
    fares = list(precios.get("tarifas") or [])
    fare_observations = list(precios.get("observaciones") or [])

    return {
        "fares": fares,
        "fare_observations": fare_observations,
        "lines_by_id": lines_by_id,
        "metadata": {
            "fare_count": len(fares),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "language": _extract_language(payload.get("peticion", "")),
            "line_count": len(lines_by_id),
            "raw_update_timestamp": actualizacion.get("fecha", ""),
            "request_timestamp": payload.get("fecha_peticion", ""),
            "route_count": len(routes_by_id),
            "source_url": source_url,
            "stop_count": len(stops_by_id),
        },
        "routes_by_id": routes_by_id,
        "stops_by_id": stops_by_id,
    }


def _extract_language(request_text: str) -> str:
    if "lenguaje=" not in request_text:
        return ""
    return request_text.split("lenguaje=", 1)[1].split("&", 1)[0]


def save_snapshot(snapshot: dict[str, Any], output_path: str | Path) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")


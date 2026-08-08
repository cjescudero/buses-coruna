from __future__ import annotations

import json
import subprocess
import time
from datetime import date
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request
from urllib.parse import urlencode
from urllib.request import urlopen


class ApiClientError(RuntimeError):
    """Raised when the live iTranvias API cannot be reached or parsed safely."""


class ITranviasApiClient:
    def __init__(
        self,
        base_url: str = "https://itranvias.com/queryitr_v3.php",
        timeout: float = 20.0,
        request_profile: str = "auto",
        retry_403: int = 2,
        allow_http_fallback: bool = True,
    ) -> None:
        self.base_url = base_url
        self.timeout = timeout
        self.request_profile = request_profile
        self.retry_403 = retry_403
        self.allow_http_fallback = allow_http_fallback

    def get_stop_times(self, stop_id: str) -> dict[str, Any]:
        raw = self._get_json({"func": 0, "dato": stop_id})
        lines = []
        for line in raw.get("buses", {}).get("lineas", []):
            buses = []
            for bus in line.get("buses", []):
                buses.append(
                    {
                        "bus_id": str(bus.get("bus")),
                        "distance_meters": _maybe_int(bus.get("distancia")),
                        "eta_minutes": _maybe_int(bus.get("tiempo")),
                        "last_stop_id": str(bus.get("ult_parada")),
                        "status": bus.get("estado"),
                    }
                )
            lines.append({"line_id": str(line.get("linea")), "buses": buses})
        return {"stop_id": str(stop_id), "lines": lines, "raw": raw}

    def get_line_buses(self, line_id: str) -> dict[str, Any]:
        raw = self._get_json({"func": 2, "dato": line_id})
        directions = []
        for direction in raw.get("paradas", []):
            stops = []
            for stop in direction.get("paradas", []):
                stops.append(
                    {
                        "stop_id": str(stop.get("parada")),
                        "buses": [
                            {
                                "bus_id": str(bus.get("bus")),
                                "distance_to_stop_km": bus.get("distancia"),
                                "status": bus.get("estado"),
                            }
                            for bus in stop.get("buses", [])
                        ],
                    }
                )
            directions.append({"direction": str(direction.get("sentido")), "stops": stops})
        return {"line_id": str(line_id), "directions": directions, "raw": raw}

    def get_line_map(self, line_id: str, show: str) -> dict[str, Any]:
        raw = self._get_json({"func": 99, "mostrar": _map_show(show), "dato": line_id})
        normalized = {"line_id": str(line_id), "show": show, "raw": raw}
        mapas = raw.get("mapas", [])
        if not mapas:
            normalized["items"] = []
            return normalized

        data = mapas[0]
        if show == "buses":
            items = []
            for direction in data.get("buses", []):
                items.append(
                    {
                        "direction": str(direction.get("sentido")),
                        "buses": [
                            {"bus_id": str(bus.get("bus")), "position": {"lon": bus.get("posx"), "lat": bus.get("posy")}}
                            for bus in direction.get("buses", [])
                        ],
                    }
                )
            normalized["items"] = items
        elif show == "stops":
            items = []
            for direction in data.get("paradas", []):
                items.append(
                    {
                        "direction": str(direction.get("sentido")),
                        "stops": [
                            {
                                "stop_id": str(stop.get("id")),
                                "name": stop.get("parada", ""),
                                "position": {"lon": stop.get("posx"), "lat": stop.get("posy")},
                            }
                            for stop in direction.get("paradas", [])
                        ],
                    }
                )
            normalized["items"] = items
        else:
            items = []
            for direction in data.get("recorridos", []):
                items.append(
                    {
                        "direction": str(direction.get("sentido")),
                        "points": _parse_route_geometry(direction.get("recorrido", "")),
                    }
                )
            normalized["items"] = items
        return normalized

    def get_departures(self, line_id: str, service_date: date) -> dict[str, Any]:
        raw = self._get_json({"func": 8, "dato": line_id, "fecha": service_date.strftime("%Y%m%d")})
        services = []
        for service in raw.get("servicios", []):
            services.append(
                {
                    "date": service.get("fecha"),
                    "service_type": service.get("tipo"),
                    "ida": service.get("ida", []),
                    "vuelta": service.get("vuelta", []),
                }
            )
        return {"line_id": str(line_id), "date": service_date.isoformat(), "services": services, "raw": raw}

    def _get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}?{urlencode(params)}"
        try:
            body = _fetch_text(
                url=url,
                timeout_seconds=self.timeout,
                request_profile=self.request_profile,
                retry_403=self.retry_403,
                allow_http_fallback=self.allow_http_fallback,
            )
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise ApiClientError(f"Invalid JSON received from iTranvias live API at {url}: {exc}") from exc
        except (HTTPError, URLError, OSError, subprocess.SubprocessError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ApiClientError(f"Unable to reach iTranvias live API at {url}: {reason}") from exc


def _map_show(show: str) -> str:
    return {"buses": "B", "stops": "P", "route": "R"}[show]


def _parse_route_geometry(raw_geometry: str) -> list[dict[str, Any]]:
    points = []
    for chunk in raw_geometry.split():
        try:
            lon, lat, order = chunk.split(",", 2)
        except ValueError:
            continue
        points.append({"lon": float(lon), "lat": float(lat), "order": int(float(order))})
    return points


def _maybe_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    return int(value)


def _request_headers(profile: str) -> dict[str, str]:
    if profile == "browser":
        return {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json,text/javascript,*/*;q=0.1",
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.7",
            "Referer": "https://itranvias.com/",
            "Origin": "https://itranvias.com",
            "Connection": "close",
        }
    return {"User-Agent": "skill-coruna-urban-bus-query/1.0", "Accept": "application/json,*/*;q=0.1"}


def _fetch_text(
    url: str,
    timeout_seconds: float,
    request_profile: str,
    retry_403: int,
    allow_http_fallback: bool,
) -> str:
    profiles = ["browser"] if request_profile == "browser" else ["default"] if request_profile == "default" else ["default", "browser"]
    attempt_urls = [url]
    if allow_http_fallback and url.startswith("https://"):
        attempt_urls.append("http://" + url[len("https://") :])

    last_error: Exception | None = None
    for target_url in attempt_urls:
        for profile in profiles:
            attempts = max(0, retry_403) + 1
            for attempt_index in range(attempts):
                try:
                    return _fetch_once(target_url, timeout_seconds=timeout_seconds, profile=profile)
                except HTTPError as exc:
                    last_error = exc
                    if exc.code in (403, 429) and attempt_index < attempts - 1:
                        time.sleep(_retry_delay_seconds(exc.code, attempt_index))
                        continue
                    break
                except (URLError, OSError, subprocess.SubprocessError) as exc:
                    last_error = exc
                    break

    if last_error is None:
        raise ApiClientError(f"Unable to reach iTranvias live API at {url}: unknown transport error")
    raise last_error


def _fetch_once(url: str, timeout_seconds: float, profile: str) -> str:
    request = Request(url, headers=_request_headers(profile))
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            return response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        if exc.code in (403, 429):
            return _fetch_once_curl(url=url, timeout_seconds=timeout_seconds, profile=profile)
        raise


def _fetch_once_curl(url: str, timeout_seconds: float, profile: str) -> str:
    headers = _request_headers(profile)
    command = [
        "curl",
        "--silent",
        "--show-error",
        "--location",
        "--compressed",
        "--max-time",
        str(max(1, int(timeout_seconds))),
        "--connect-timeout",
        "5",
        "-w",
        "\n%{http_code}",
        url,
    ]
    for key, value in headers.items():
        command.extend(["-H", f"{key}: {value}"])

    completed = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        stderr = (completed.stderr or "").strip() or "curl_failed"
        raise URLError(stderr)

    output = completed.stdout or ""
    body, separator, status_text = output.rpartition("\n")
    if not separator:
        body = output
        status_text = ""
    status_code = _safe_int(status_text.strip())
    if status_code is None:
        return body
    if 200 <= status_code < 300:
        return body
    raise HTTPError(url=url, code=status_code, msg=f"curl_http_{status_code}", hdrs=None, fp=None)


def _retry_delay_seconds(status_code: int, attempt_index: int) -> float:
    base = 0.6 if status_code == 403 else 1.0
    delay = base * (2**attempt_index)
    return min(delay, 4.0)


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            return int(raw)
        except ValueError:
            return None
    return None

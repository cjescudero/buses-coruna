from __future__ import annotations

import re
import unicodedata
from typing import Any


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def coerce_str(value: Any) -> str:
    return "" if value is None else str(value)


def route_kind_from_index(route_index: int) -> str:
    if route_index == 0:
        return "ida"
    if route_index == 1:
        return "vuelta"
    return "variante"


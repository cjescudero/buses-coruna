#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

SKILL_ROOT = Path(__file__).resolve().parents[1]
SRC = SKILL_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from coruna_bus_query.static_snapshot import STATIC_QUERY_PATH, build_static_dato, normalize_static_payload, save_snapshot
from coruna_bus_query.static_reference import build_static_reference, save_static_reference


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh the static A Coruña bus snapshot.")
    parser.add_argument("--base-url", default=STATIC_QUERY_PATH)
    parser.add_argument("--language", default="gl")
    parser.add_argument(
        "--output",
        default=str(SKILL_ROOT / "data" / "static_snapshot.json"),
    )
    parser.add_argument(
        "--reference-output",
        default=str(SKILL_ROOT / "data" / "reference" / "stops_and_lines.json"),
    )
    parser.add_argument("--timeout", type=float, default=20.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    params = {"func": 7, "dato": build_static_dato(args.language)}
    with urlopen(f"{args.base_url}?{urlencode(params)}", timeout=args.timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))

    snapshot = normalize_static_payload(payload, source_url=args.base_url)
    reference = build_static_reference(snapshot)
    save_snapshot(snapshot, args.output)
    save_static_reference(reference, args.reference_output)
    print(
        json.dumps(
            {
                "output": str(Path(args.output).resolve()),
                "reference_output": str(Path(args.reference_output).resolve()),
                "metadata": snapshot["metadata"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

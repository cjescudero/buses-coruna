# API summary

Endpoint base: `https://itranvias.com/queryitr_v3.php`

## Operational policy

- Treat `data/static_snapshot.json` as the default source for stops, lines, fares, and route structure.
- Use live endpoints only for ETAs, live bus positions, or date-specific departures.
- Do not browse the web for normal bus questions. Use web lookup only to map an external place or landmark to the nearest stop when the local snapshot is not enough.

## Static

- `func=7&dato=20160101T000000_<lang>_0_20160101T000000`
- Return static network data under `iTranvias.actualizacion`
- Snapshot fields used by the skill:
  - `lineas`
  - `paradas`
  - `tarifas`

## Dynamic

- `func=0&dato=<stop_id>`: next buses for one stop
- `func=2&dato=<line_id>`: buses positioned over route progress
- `func=8&dato=<line_id>&fecha=YYYYMMDD`: departures for one line and day
- `func=99&mostrar=B&dato=<line_id>`: geographic bus positions
- `func=99&mostrar=P&dato=<line_id>`: stop coordinates for a line
- `func=99&mostrar=R&dato=<line_id>`: route geometry string

## Response quirks

- `resultado=OK` does not guarantee meaningful content.
- Some endpoints return IDs as strings and others as integers.
- `sentido` can include values beyond `0` and `1`.
- `recorrido` is a single string with whitespace-separated points.

# Repository Guidelines

## Package Layout

This is an Agent Plugins v1.0.0 package. Keep `plugin.json` and `mcp.json` at
the repository root: their schema versions must match and no component metadata
belongs inline in `plugin.json`.

- `skills/skill-coruna-urban-bus-query/` provides static stop, route, and POI
  queries plus narrowly scoped live data.
- `skills/skill-coruna-bus-live-arrivals/` provides direct iTranvias arrival
  queries.
- `mcp-server/` contains the TypeScript MCP source, integration tests, local
  catalogue, and distributable runtime bundle.
- `schemas/1.0.0/` contains the official schemas; `scripts/validate_plugin.py`
  checks package structure, paths, manifests, and skill frontmatter.

Each skill must remain an immediate child of `skills/` with a matching
`SKILL.md` name. Do not add absolute paths, symlinks that escape the package, or
client-specific fields to the portable manifests.

## Build, Test, and Validation

Run commands from the plugin root unless stated otherwise:

```bash
python3 scripts/validate_plugin.py
cd mcp-server && npm ci
npm run typecheck
npm test
npm run bundle
cd ..
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s skills/skill-coruna-urban-bus-query/tests
PYTHONDONTWRITEBYTECODE=1 python3 skills/skill-coruna-bus-live-arrivals/scripts/query_arrivals.py --help
```

Use Node.js 20.19+ and Python 3. `npm test` rebuilds `mcp-server/dist/`; always
run `npm run bundle` afterwards so `dist/main.js` is the self-contained runtime
shipped by `mcp.json`. MCP integration tests use a local simulated API and may
need permission to bind loopback sockets; they must not call public iTranvias.

## Runtime and Data Constraints

Keep `mcp-server/dist/main.js` and `mcp-server/dist/mcp-app.html`: they are
intentional release artifacts. Do not commit `node_modules/`, `.venv/`, caches,
`.env` files, secrets, or Python bytecode. The MCP default transport is `stdio`;
never write logs to stdout. Static catalogues are versioned data. Live arrivals
need HTTP/HTTPS access to `itranvias.com`; never fabricate real-time results or
refresh a catalogue during a normal query.

## Style and Changes

Use ESM TypeScript with the existing TypeScript configuration and Python with
four-space indentation. Preserve stable JSON response shapes and Spanish
user-facing bus terminology. Add or update tests whenever routing, parsing,
catalogue handling, tool schemas, or cache behavior changes. There is no Git
history in this directory; if Git is initialized, use focused imperative
commits such as `fix: preserve arrival cache metadata`.

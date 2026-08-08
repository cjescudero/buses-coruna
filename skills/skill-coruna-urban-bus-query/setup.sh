#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")"

rebuild_venv=0

if [ -d .venv ] && [ ! -x .venv/bin/python3 ]; then
  rebuild_venv=1
fi

if [ -d .venv ] && [ "$rebuild_venv" -eq 0 ]; then
  if ! ./.venv/bin/python3 -c 'import sys; raise SystemExit(0 if sys.prefix != sys.base_prefix else 1)' >/dev/null 2>&1; then
    rebuild_venv=1
  fi
fi

if [ -d .venv ] && [ "$rebuild_venv" -eq 1 ]; then
  rm -rf .venv
fi

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi

if ! ./.venv/bin/python3 -m pip --version >/dev/null 2>&1; then
  ./.venv/bin/python3 -m ensurepip --upgrade
fi

./.venv/bin/python3 -m pip install -r requirements.txt

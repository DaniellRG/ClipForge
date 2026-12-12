#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/backend"
PY=../.venv/bin/python
[ -x "$PY" ] || PY=python3
exec "$PY" -m app.main --open

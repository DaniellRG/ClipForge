#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python3}"
VENV="$ROOT/.venv-linux"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo "Python 3 no está instalado. Instálalo desde el gestor de paquetes de tu distribución." >&2
  exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  "$PYTHON" -m venv "$VENV"
fi

"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple "torch==2.14.0"
"$VENV/bin/python" -m pip install -r "$ROOT/requirements-linux.txt"

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  echo "ClipForge necesita ffmpeg y ffprobe. Instálalos con el gestor de paquetes de tu distribución y vuelve a ejecutar este script." >&2
  exit 1
fi

cd "$ROOT/backend"
exec "$VENV/bin/python" -m app.desktop_entry

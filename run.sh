#!/usr/bin/env bash
# Start QA Sentinel in development.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8000}"
HOST="${HOST:-0.0.0.0}"

if [ ! -x .venv/bin/uvicorn ]; then
  echo "→ creating virtualenv and installing dependencies"
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip
  .venv/bin/pip install -q -r requirements.txt
  .venv/bin/python -m playwright install chromium
fi

# Chromium on minimal images: extract the missing shared libraries once.
if [ ! -d runtime/sysroot/usr/lib/x86_64-linux-gnu ] && command -v apt-get >/dev/null; then
  bash scripts/fetch-browser-deps.sh || echo "! browser deps could not be installed; runs will report the engine as unavailable"
fi

exec .venv/bin/uvicorn app.main:app --host "$HOST" --port "$PORT" "$@"

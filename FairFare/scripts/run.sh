#!/usr/bin/env bash
# Start FairFare with one command: builds the web app if it changed, then serves
# everything (web app, REST API, WebSocket) on http://localhost:8000.
#
#   scripts/run.sh                      # default city (New York; see DEFAULT_PREFERENCE in api/app.py)
#   FAIRFARE_CITY=bengaluru scripts/run.sh
#   PORT=8001 scripts/run.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8000}"
cd "$ROOT"

if [ ! -x .venv/bin/python ]; then
  echo "No venv yet. Create it once:"
  echo "  /opt/homebrew/bin/python3.14 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html -newer frontend/dist/index.html -print -quit)" ]; then
  echo "Building the web app..."
  (cd frontend && { [ -d node_modules ] || npm install; } && npx vite build >/dev/null)
fi

for c in nyc chicago bengaluru; do
  [ -f "data/bundles/$c/meta.json" ] || echo "note: no $c bundle (cd backend && ../.venv/bin/python -m fairfare.cities build $c)"
  [ -f "data/models/$c/ours.npz" ] || echo "note: no $c models (cd backend && ../.venv/bin/python -m fairfare.training $c)"
done

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $PORT is already in use (an older FairFare server?)."
  echo "Stop it (Ctrl+C in its terminal) or run: PORT=8001 scripts/run.sh"
  exit 1
fi

echo ""
echo "  FairFare  http://localhost:$PORT"
echo "  Rider     http://localhost:$PORT/rider"
echo "  Driver    http://localhost:$PORT/driver?id=200   (Ramesh; 201 Suresh, 202 Mohan)"
echo "  Control   http://localhost:$PORT/control"
echo ""
cd backend
exec env PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/uvicorn fairfare.api.app:app --host 127.0.0.1 --port "$PORT"

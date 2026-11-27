#!/usr/bin/env bash
# Start FairFare (web app, REST API and WebSocket) on http://127.0.0.1:${PORT:-8000}
#   ./run.sh                       New York first (the thesis city)
#   FAIRFARE_CITY=chicago ./run.sh  or bengaluru
#   PORT=8001 ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-8000}"

if [ ! -x FairFare/.venv/bin/python ]; then
  echo "Run ./install.sh first."
  exit 1
fi

echo ""
echo "  FairFare       http://127.0.0.1:$PORT"
echo "  Rider          http://127.0.0.1:$PORT/rider"
echo "  Driver         http://127.0.0.1:$PORT/driver?id=200   (Ramesh; 201 Suresh, 202 Mohan)"
echo "  Control room   http://127.0.0.1:$PORT/control"
echo ""
echo "  The first start takes up to a minute. Stop with Ctrl+C."
echo ""
cd FairFare/backend
exec env PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 ../.venv/bin/python -m uvicorn \
  fairfare.api.app:app --host 127.0.0.1 --port "$PORT"

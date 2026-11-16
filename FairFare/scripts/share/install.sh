#!/usr/bin/env bash
# One-time setup: a Python virtual environment in FairFare/.venv with FairFare's packages.
#   ./install.sh                                  (finds Python 3.12 or newer)
#   PYTHON=/path/to/python3.12 ./install.sh       (use this Python)
set -euo pipefail
cd "$(dirname "$0")"

ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1; }

PY="${PYTHON:-}"
if [ -n "$PY" ] && ! ok "$PY"; then
  echo "$PY is not Python 3.12 or newer."
  exit 1
fi
if [ -z "$PY" ]; then
  for c in python3.14 python3.13 python3.12 python3 python; do
    if command -v "$c" >/dev/null 2>&1 && ok "$c"; then PY="$c"; break; fi
  done
fi
if [ -z "$PY" ]; then
  echo "FairFare needs Python 3.12 or newer: https://www.python.org/downloads/"
  exit 1
fi

echo "Using $("$PY" --version 2>&1) ($(command -v "$PY"))"
"$PY" -m venv FairFare/.venv
FairFare/.venv/bin/python -m pip install --disable-pip-version-check -r FairFare/requirements.txt
echo ""
echo "Done. Start FairFare with ./run.sh"

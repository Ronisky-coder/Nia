#!/usr/bin/env bash
# Nia setup and self-test for macOS and Linux. Run from this folder:  bash setup_unix.sh
set -euo pipefail
cd "$(dirname "$0")"
PY=""
for cand in python3.13 python3.12 python3.11 python3; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then PY="$cand"; break; fi
done
[ -n "$PY" ] || { echo "STOP: Python 3.11 or newer not found. Install it from https://www.python.org/downloads/"; exit 1; }
echo "Using $PY ($($PY --version))"
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python scripts/dev.py test
python scripts/try_it.py
echo "All good. Next time:  source .venv/bin/activate"

#!/usr/bin/env bash
# Start the isolated V2 app on loopback. No legacy .env or data is imported.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  printf 'Python interpreter not found: %s\n' "$PYTHON_BIN" >&2
  exit 1
fi

if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  printf 'V2 requires Python 3.11 or newer.\n' >&2
  exit 1
fi

cd "$ROOT"
if [[ ! -x ".venv/bin/python" ]]; then
  "$PYTHON_BIN" -m venv .venv
fi

# Dependencies are installed only inside the V2 virtual environment.
source .venv/bin/activate
python -m pip install -e .
exec python -m grok_v2

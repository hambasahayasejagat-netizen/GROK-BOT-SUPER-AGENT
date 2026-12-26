#!/data/data/com.termux/files/usr/bin/bash
# V3-only entry point. Does not edit, stop, or invoke the V2 boot launcher.
set -euo pipefail

if [[ -z "${PREFIX:-}" || "${PREFIX}" != /data/data/com.termux/files/usr ]]; then
  echo "TASK=bridge_v3_managed_start"
  echo "RESULT=BLOCKED"
  echo "REASON=TERMUX_PREFIX_NOT_DETECTED"
  exit 2
fi

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
exec "${PREFIX}/bin/python" -B "${ROOT}/scripts/start_bridge_v3_managed.py"

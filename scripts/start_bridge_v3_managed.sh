#!/data/data/com.termux/files/usr/bin/bash
# Request a V3-only task owned by TermuxService. Never edit or invoke the V2 boot launcher.
set -euo pipefail

if [[ -z "${PREFIX:-}" || "${PREFIX}" != /data/data/com.termux/files/usr ]]; then
  echo "TASK=bridge_v3_managed_start"
  echo "RESULT=BLOCKED"
  echo "REASON=TERMUX_PREFIX_NOT_DETECTED"
  exit 2
fi

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
SUPERVISOR="${ROOT}/bridge_v3_supervisor.py"
PYTHON="${PREFIX}/bin/python"
AM="$(command -v am || true)"

if [[ ! -f "${SUPERVISOR}" || -L "${SUPERVISOR}" || ! -x "${PYTHON}" || -z "${AM}" ]]; then
  echo "TASK=bridge_v3_managed_start"
  echo "RESULT=BLOCKED"
  echo "REASON=V3_RUNTIME_FILES_UNAVAILABLE"
  exit 2
fi

# RUN_COMMAND_BACKGROUND=true makes TermuxService own the long-running task.
# The Python supervisor itself remains in the foreground and supervises its child.
"${AM}" startservice \
  -n com.termux/com.termux.app.RunCommandService \
  -a com.termux.RUN_COMMAND \
  --es com.termux.RUN_COMMAND_PATH "${PYTHON}" \
  --esa com.termux.RUN_COMMAND_ARGUMENTS "-B,${SUPERVISOR}" \
  --es com.termux.RUN_COMMAND_WORKDIR "${ROOT}" \
  --ez com.termux.RUN_COMMAND_BACKGROUND true

echo "TASK=bridge_v3_managed_start"
echo "REQUEST_SUBMITTED=YES"
echo "TASK_OWNERSHIP=TERMUX_SERVICE_REQUESTED"
echo "V2_LAUNCHER=UNTOUCHED"
echo "RUNTIME_VERIFICATION=NOT_PERFORMED"

#!/usr/bin/env bash
# Run the hidden V2 provider setup and report only a non-sensitive result to Issue #1.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONFIG_SCRIPT="$ROOT/v2/scripts/configure_provider_termux.sh"
LOG_DIR="$HOME/.grok-bot-super-agent-v2/logs"
LOG_FILE="$LOG_DIR/provider-setup.log"

if [[ ! -t 0 ]]; then
  printf 'Jalankan langsung dari terminal interaktif Termux.\n' >&2
  exit 2
fi
if [[ ! -f "$CONFIG_SCRIPT" ]]; then
  printf 'Skrip konfigurasi V2 tidak ditemukan.\n' >&2
  exit 2
fi

mkdir -p "$LOG_DIR" || exit 2
chmod 700 "$HOME/.grok-bot-super-agent-v2" "$LOG_DIR" 2>/dev/null || true
umask 077

printf 'Konfigurasi provider V2. API key dimasukkan tersembunyi.\n'
bash "$CONFIG_SCRIPT" 2>&1 | tee "$LOG_FILE"
CONFIG_RC=${PIPESTATUS[0]}

RESULT="FAILED"
if [[ "$CONFIG_RC" -eq 0 ]]; then
  if PYTHONPATH="$ROOT/v2${PYTHONPATH:+:$PYTHONPATH}" python -c 'from grok_v2.provider_config import load_provider_settings; s=load_provider_settings(); raise SystemExit(0 if s.get("groq_api_key") else 1)' >/dev/null 2>&1; then
    RESULT="SUCCESS"
  else
    RESULT="FAILED_VERIFICATION"
  fi
elif [[ "$CONFIG_RC" -eq 130 ]]; then
  RESULT="CANCELLED"
fi

export RESULT CONFIG_RC
python - "$ROOT" <<'PY'
import os
import sys
from pathlib import Path
from dotenv import dotenv_values
import requests

root = Path(sys.argv[1])
env = dotenv_values(root / ".env")
token = env.get("GITHUB_TOKEN")
if not isinstance(token, str) or not token.strip():
    print("LAPORAN GITHUB GAGAL: token bridge tidak tersedia di .env.")
    raise SystemExit(3)

body = (
    "GROK-REPORT: V2-PROVIDER-SETUP\n"
    f"RESULT: {os.environ.get('RESULT', 'UNKNOWN')}\n"
    f"EXIT_CODE: {os.environ.get('CONFIG_RC', 'unknown')}\n"
    "SECRET_STATUS: API key tidak dimasukkan ke laporan atau log.\n"
    "CONFIG_SCOPE: V2-only private config; legacy .env tidak diubah.\n"
)
url = "https://api.github.com/repos/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/issues/1/comments"
response = requests.post(
    url,
    headers={
        "Authorization": f"Bearer {token.strip()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    },
    json={"body": body},
    timeout=20,
    allow_redirects=False,
)
if 300 <= response.status_code < 400:
    print("LAPORAN GITHUB GAGAL: redirect ditolak.")
    raise SystemExit(3)
response.raise_for_status()
print("LAPORAN GITHUB ISSUE #1 TERKIRIM.")
PY
REPORT_RC=$?

if [[ "$REPORT_RC" -ne 0 ]]; then
  printf 'Konfigurasi: %s. Laporan otomatis gagal; jangan anggap tahap selesai.\n' "$RESULT"
  exit 3
fi

printf 'HASIL: %s | laporan Issue #1 terkirim.\n' "$RESULT"
[[ "$RESULT" == "SUCCESS" ]]

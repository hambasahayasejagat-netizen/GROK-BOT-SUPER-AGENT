#!/usr/bin/env bash
# Run hidden V2 provider setup and report only a non-sensitive result to Issue #1.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONFIG_SCRIPT="$ROOT/v2/scripts/configure_provider_termux.sh"
PYTHONPATH_VALUE="$ROOT/v2${PYTHONPATH:+:$PYTHONPATH}"

if [[ ! -t 0 ]]; then
  printf 'Jalankan langsung dari terminal interaktif Termux.\n' >&2
  exit 2
fi
if [[ ! -f "$CONFIG_SCRIPT" || ! -f "$ROOT/v2/grok_v2/provider_config.py" ]]; then
  printf 'Skrip atau modul konfigurasi V2 tidak lengkap.\n' >&2
  exit 2
fi

# Check the module before requesting any secret input.
if ! PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import load_provider_settings' >/dev/null 2>&1; then
  printf 'Modul konfigurasi V2 gagal dimuat; API key tidak diminta.\n' >&2
  exit 2
fi

CONFIG_PATH="$HOME/.config/grok-bot-super-agent-v2/provider.json"
BEFORE_MTIME=0
if [[ -f "$CONFIG_PATH" ]]; then
  BEFORE_MTIME="$(stat -c %Y "$CONFIG_PATH" 2>/dev/null || printf 0)"
fi

RESULT="FAILED"
CONFIG_RC=0
if PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import load_provider_settings; s=load_provider_settings(); raise SystemExit(0 if s.get("groq_api_key") else 1)' >/dev/null 2>&1; then
  # A prior attempt may have saved the config even if Python exited with 120.
  # Do not prompt again or overwrite a valid existing key.
  RESULT="ALREADY_CONFIGURED"
else
  printf 'Konfigurasi provider V2. API key dimasukkan tersembunyi.\n'
  # Keep the child's stdin/stdout/stderr attached directly to the interactive TTY.
  # Avoid piping interactive getpass/input through tee, which can cause exit 120.
  bash "$CONFIG_SCRIPT"
  CONFIG_RC=$?

  if PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import load_provider_settings; s=load_provider_settings(); raise SystemExit(0 if s.get("groq_api_key") else 1)' >/dev/null 2>&1; then
    AFTER_MTIME="$(stat -c %Y "$CONFIG_PATH" 2>/dev/null || printf 0)"
    if [[ "$CONFIG_RC" -eq 0 ]]; then
      RESULT="SUCCESS"
    elif [[ "$CONFIG_RC" -eq 120 && "$AFTER_MTIME" -gt "$BEFORE_MTIME" ]]; then
      RESULT="SAVED_EXIT_WARNING"
    else
      RESULT="VERIFIED_CONFIG_WITH_EXIT_WARNING"
    fi
  elif [[ "$CONFIG_RC" -eq 130 ]]; then
    RESULT="CANCELLED"
  elif [[ "$CONFIG_RC" -eq 0 ]]; then
    RESULT="FAILED_VERIFICATION"
  fi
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
[[ "$RESULT" == "SUCCESS" || "$RESULT" == "ALREADY_CONFIGURED" || "$RESULT" == "SAVED_EXIT_WARNING" || "$RESULT" == "VERIFIED_CONFIG_WITH_EXIT_WARNING" ]]

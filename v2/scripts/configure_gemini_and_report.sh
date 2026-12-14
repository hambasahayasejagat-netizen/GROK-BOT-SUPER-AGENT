#!/usr/bin/env bash
# Hidden Gemini setup; report only non-secret status to GitHub Issue #1.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONFIG="$HOME/.config/grok-bot-super-agent-v2/provider.json"
PYTHONPATH_VALUE="$ROOT/v2${PYTHONPATH:+:$PYTHONPATH}"
if [[ ! -t 0 ]]; then printf "Jalankan langsung dari Termux interaktif.\n" >&2; exit 2; fi
if ! PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import gemini_main,load_provider_settings' >/dev/null 2>&1; then printf "Modul Gemini V2 belum lengkap.\n" >&2; exit 2; fi
RESULT=FAILED; RC=0
if PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import load_provider_settings; s=load_provider_settings(); raise SystemExit(0 if s.get("chat_provider")=="gemini" and s.get("gemini_api_key") else 1)' >/dev/null 2>&1; then
  RESULT=ALREADY_CONFIGURED
else
  printf "Setup Gemini V2. API key dimasukkan tersembunyi.\n"
  PYTHONPATH="$PYTHONPATH_VALUE" bash "$ROOT/v2/scripts/configure_gemini_termux.sh"; RC=$?
  if PYTHONPATH="$PYTHONPATH_VALUE" python -c 'from grok_v2.provider_config import load_provider_settings; s=load_provider_settings(); raise SystemExit(0 if s.get("chat_provider")=="gemini" and s.get("gemini_api_key") else 1)' >/dev/null 2>&1; then RESULT=SUCCESS; elif [[ "$RC" -eq 130 ]]; then RESULT=CANCELLED; fi
fi
export RESULT RC
python - "$ROOT" <<'PY'
import os,sys
from pathlib import Path
from dotenv import dotenv_values
import requests
root=Path(sys.argv[1]); token=dotenv_values(root/".env").get("GITHUB_TOKEN")
if not isinstance(token,str) or not token.strip(): print("LAPORAN ISSUE #1 GAGAL: token tidak tersedia."); raise SystemExit(3)
body=("GROK-REPORT: V2-GEMINI-SETUP\n"+f"RESULT: {os.environ.get('RESULT','UNKNOWN')}\n"+f"EXIT_CODE: {os.environ.get('RC','unknown')}\n"+"SECRET_STATUS: API key tidak dicetak atau dilaporkan.\nCONFIG_SCOPE: V2-only private provider.json; legacy .env tidak diubah.\n")
url="https://api.github.com/repos/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/issues/1/comments"
r=requests.post(url,headers={"Authorization":f"Bearer {token.strip()}","Accept":"application/vnd.github+json"},json={"body":body},timeout=20,allow_redirects=False)
if r.status_code!=201: print(f"LAPORAN ISSUE #1 GAGAL: HTTP {r.status_code}"); raise SystemExit(3)
print("LAPORAN ISSUE #1 TERKIRIM.")
PY
REPORT_RC=$?
if [[ "$REPORT_RC" -ne 0 ]]; then printf "Setup %s; laporan gagal.\n" "$RESULT"; exit 3; fi
printf "HASIL: %s | laporan Issue #1 terkirim.\n" "$RESULT"
[[ "$RESULT" == SUCCESS || "$RESULT" == ALREADY_CONFIGURED ]]

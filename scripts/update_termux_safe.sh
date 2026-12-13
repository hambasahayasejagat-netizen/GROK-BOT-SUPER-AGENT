#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

EXPECTED_REPO="hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "ERROR: Jalankan dari dalam folder repository GROK BOT SUPER AGENT."
  exit 1
}
cd "$ROOT"

ORIGIN="$(git remote get-url origin 2>/dev/null || true)"
case "$ORIGIN" in
  *"$EXPECTED_REPO"*) ;;
  *) echo "ERROR: remote origin bukan repository yang diharapkan; tidak ada perubahan."; exit 1 ;;
esac

BRANCH="$(git branch --show-current)"
if [ "$BRANCH" != "main" ]; then
  echo "ERROR: Branch lokal saat ini '$BRANCH', bukan 'main'. Tidak akan berpindah branch otomatis."
  exit 1
fi

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "ERROR: Ada perubahan pada file yang dilacak Git. Backup/commit secara terpisah dahulu; updater berhenti aman."
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$ROOT/../GROK-BOT-SUPER-AGENT-backup-$STAMP"
mkdir -p "$BACKUP"
for item in memory.json profile_facts.json tasks.json game_vision; do
  if [ -e "$ROOT/$item" ]; then
    cp -a "$ROOT/$item" "$BACKUP/"
  fi
done
echo "Backup data lokal: $BACKUP"

echo "Mengambil pembaruan dari origin/main..."
git fetch origin main
git merge --ff-only origin/main

echo "Memasang dependensi sesuai constraints-ci.txt..."
python -m pip install -r requirements.txt -c constraints-ci.txt

echo "Memeriksa sintaks Python..."
python -m py_compile app.py agent_api.py agent_core.py game_vision_service.py

echo
echo "PEMBARUAN SOURCE DAN DEPENDENSI SELESAI."
echo "Data lokal tidak dihapus. Backup tersimpan di: $BACKUP"
echo "Jika Flask lama masih berjalan, hentikan hanya proses app.py yang memang milik GROK BOT,"
echo "lalu jalankan: python app.py"
echo "Buka http://127.0.0.1:5000 dan periksa bagian RollerCoin Game Vision."

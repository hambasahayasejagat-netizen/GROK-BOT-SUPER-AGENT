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
  *) echo "ERROR: remote origin bukan repository yang diharapkan; berhenti."; exit 1 ;;
esac

BRANCH="$(git branch --show-current)"
if [ "$BRANCH" != "main" ]; then
  echo "ERROR: Branch lokal '$BRANCH', bukan main. Tidak berpindah branch otomatis."
  exit 1
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$ROOT/../GROK-BOT-SUPER-AGENT-recovery-$STAMP"
mkdir -p "$BACKUP"

echo "1/6 - Backup data lokal dan catatan perubahan..."
for item in memory.json profile_facts.json tasks.json game_vision; do
  if [ -e "$ROOT/$item" ]; then cp -a "$ROOT/$item" "$BACKUP/"; fi
done
git status --short > "$BACKUP/git-status-before.txt"
git diff --binary > "$BACKUP/working-tree.patch"
git diff --cached --binary > "$BACKUP/staged.patch"
for item in app.py .gitignore; do
  if [ -f "$ROOT/$item" ]; then cp -a "$ROOT/$item" "$BACKUP/"; fi
done

echo "2/6 - Ambil metadata terbaru dari GitHub..."
git fetch origin main

if ! git merge-base --is-ancestor HEAD origin/main; then
  echo "ERROR: main lokal dan origin/main tidak dapat fast-forward dengan aman."
  echo "Tidak ada stash, reset, merge, atau perubahan source yang dilakukan."
  echo "Backup/catatan awal: $BACKUP"
  exit 1
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "3/6 - Simpan seluruh perubahan tracked dan file untracked ke Git stash..."
  git stash push --include-untracked -m "termux-safe-recovery-$STAMP"
  STASH_REF="$(git rev-parse -q --verify refs/stash)"
  echo "$STASH_REF" > "$BACKUP/stash-commit.txt"
  echo "Perubahan lokal disimpan di stash: $STASH_REF"
else
  echo "3/6 - Working tree sudah bersih; tidak perlu stash."
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "ERROR: Working tree belum bersih setelah backup/stash. Tidak melanjutkan update."
  echo "Backup: $BACKUP"
  exit 1
fi

echo "4/6 - Fast-forward main ke origin/main..."
git merge --ff-only origin/main

echo "5/6 - Pasang dependensi dan periksa sintaks..."
python -m pip install -r requirements.txt -c constraints-ci.txt
python -m compileall -q app.py agent_core.py agent_api.py approval_security.py dashboard_auth.py game_vision_service.py providers services

echo "6/6 - Verifikasi hasil..."
git status -sb
echo
echo "PEMBARUAN SOURCE SELESAI."
echo "Backup data dan patch: $BACKUP"
if [ -f "$BACKUP/stash-commit.txt" ]; then
  echo "Perubahan lokal lama tetap tersimpan di Git stash: $(cat "$BACKUP/stash-commit.txt")"
  echo "JANGAN jalankan git stash pop sebelum perubahan lama ditinjau."
fi
echo "Flask tidak dihentikan otomatis. Restart manual hanya setelah memastikan proses yang benar."
echo "Dashboard: http://127.0.0.1:5000"

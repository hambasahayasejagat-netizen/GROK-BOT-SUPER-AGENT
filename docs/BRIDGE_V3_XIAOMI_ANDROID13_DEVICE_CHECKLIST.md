# Bridge V3 — Checklist Uji Perangkat Xiaomi Android 13 (Termux)

Tanggal: 2026-12-26 (revisi audit kesiapan perangkat). Dokumen ini adalah checklist untuk owner. Tidak ada perintah pada HP yang dijalankan saat checklist ini dibuat. Aktivasi Bridge V3 belum dilakukan.

Aturan keras:
- Jangan mengubah authentication store, Bridge V2, atau launcher V2.
- Jangan menampilkan, menyalin, atau melampirkan nilai token ke Issue #112. Jangan menambahkan `--show-token` pada perintah `gh`.
- Jalankan tahap secara berurutan. Berhenti pada kegagalan pertama.
- Perintah yang ditandai **READ-ONLY** hanya membaca. Langkah pemasangan paket, perubahan properti Termux, start/unlock keyring, dan export environment adalah prasyarat manual owner di luar pemeriksaan read-only.
- Tahap 5 dan seterusnya hanya boleh dijalankan setelah owner menyetujui aktivasi.
- Jangan menjalankan `force-stop` Termux atau menghentikan layanan Termux global.

Setiap tahap yang ditandai **LAPOR OTOMATIS** mengirim komentar berisi `KEY=VALUE` ke Issue #112 dan memverifikasi HTTP 201, ID bilangan bulat positif, isi, serta penulis komentar. Tidak ada token yang dicetak atau dilampirkan. Jika pengiriman gagal, skrip mencetak `ISSUE_112_REPORT=FAILED` atau `REPORT_DELIVERY=FAILED`, tidak mencetak `PASS`, dan keluar dengan kode bukan nol; berhenti dan catat pesan itu.

## Tahap 0 — Keputusan owner (tanpa HP)

1. Tutup PR #130 tanpa merge. PR #130 duplikat PR #132: tree keduanya sama.
2. Merge PR #132 terlebih dahulu, lalu PR #131.
3. Pastikan owner sudah membaca `docs/BRIDGE_V3_READY_FOR_ACTIVATION.md` dan menyetujui uji perangkat.
4. Jangan melakukan perubahan authentication store atau launcher V2 pada tahap ini.

Status: belum dilakukan. Tidak ada PR yang di-merge atau ditutup.

## Tahap 1 — Inventaris READ-ONLY di Termux (manual, tanpa laporan otomatis)

Jalankan di sesi Termux biasa, bukan dari Bridge V3. Perintah di blok ini read-only:

```bash
pkg list-installed | grep -E '^(gh|dbus|gnome-keyring|termux-tools)/'
gh --version
command -v am termux-wake-lock termux-wake-unlock getprop
grep -Hn '^[[:space:]]*allow-external-apps' ~/.termux/termux.properties ~/.config/termux/termux.properties 2>/dev/null || echo "allow-external-apps NOT FOUND"
```

Nilai yang diharapkan:
- `gh` terpasang dan versinya >= 2.81 (`--json hosts` perlu gh >= 2.81; Termux saat ini menyediakan 2.108.0).
- `dbus` dan `gnome-keyring` terpasang. `gnome-keyring` ada di repo `x11`.
- `am` tersedia (dipakai managed start untuk `am startservice`). `getprop` tersedia atau fallback skrip yang dipakai.
- `termux-wake-lock` dan `termux-wake-unlock` ada (dari `termux-tools`).
- `allow-external-apps = true` ada di `~/.termux/termux.properties` atau `~/.config/termux/termux.properties`. Launcher membaca kedua lokasi dan hanya menerima nilai `true`. Setelah mengubah file, jalankan `termux-reload-settings`.

Jika `grep` keluar dengan kode 1, berarti paket atau baris properti belum ada; itu bukan kegagalan shell. Jika paket belum ada, owner dapat memasangnya secara manual (langkah ini mengubah sistem Termux, bukan read-only):

```bash
pkg install gh dbus termux-tools
pkg install x11-repo
pkg install gnome-keyring
```

Jangan mencetak isi `.env`, token, atau berkas kredensial lain.

Status: **BLOCKED** sampai paket, `am`, helper wake lock, dan properti di atas terverifikasi di HP.

## Tahap 2 — Sesi D-Bus dan unlock GNOME Keyring (manual)

Keyring Termux `gnome-keyring` 51.1 dibangun tanpa PAM/systemd. Keyring tidak unlock otomatis saat boot. Owner harus:
1. Menjalankan sesi D-Bus dan `gnome-keyring-daemon --start --components=secrets` dengan metode yang owner pakai di Termux.
2. Unlock keyring secara manual.
3. Mengekspor `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, dan `XDG_RUNTIME_DIR` di shell yang sama yang nanti menjalankan Tahap 4. Launcher hanya meneruskan allowlist non-rahasia ini lewat argumen `--runtime-env`. Jika `XDG_RUNTIME_DIR` sudah ada, pertahankan; jangan arahkan ke direktori publik.
4. Memeriksa kredensial yang sudah ada tanpa login ulang dan tanpa mengubah authentication store (perintah ini read-only dan tidak me-refresh token):

```bash
gh auth status --json hosts --hostname github.com --active --no-refresh
```

`gh auth status` tanpa `--no-refresh` dapat me-refresh dan merotasi token yang hampir kedaluwarsa sehingga menulis ke authentication store. Karena itu pemeriksaan manual ini memakai `--no-refresh`. Jangan menambahkan `--show-token`; output JSON tanpa flag itu tidak memuat nilai token.

Nilai yang diharapkan: `state: success`, `active: true`, `login` milik owner, dan `tokenSource: keyring`. Jangan menyalin nilai token. Jika `tokenSource` bukan `keyring`, atau `state` bukan `success` (misalnya token kedaluwarsa), berhenti dan minta keputusan owner. Jangan reset, login ulang, atau mengganti authentication store.

Catatan: skrip V3 di Tahap 3–5 memakai `bridge_v3_github_auth.fresh_github_token()`. Sesuai desain, `gh auth token` dapat me-refresh token OAuth saat skrip dijalankan setelah owner menyetujui uji. Itu bagian dari runtime V3, bukan perubahan authentication store manual.

Status: **BLOCKED** sampai `tokenSource: keyring` terbukti di HP.

## Tahap 3 — Preflight READ-ONLY dan laporan otomatis

Jalankan dari root repo, pada checkout `main` yang bersih dan sama dengan `origin/main`, tanpa file lokal/untracked lain. Jika checkout tidak di `main` atau kotor, `activate_bridge_v3_sidecar.py` akan menolak dengan `LOCAL_BRANCH_NOT_MAIN` atau `TRACKED_WORKTREE_NOT_CLEAN`.

```bash
python scripts/report_termux_checkout_diagnostics.py
python scripts/activate_bridge_v3_sidecar.py
python scripts/verify_bridge_v3_termux_and_report.py
```

Hasil yang diharapkan:
- `report_termux_checkout_diagnostics.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC` ke Issue #112. Mode read-only: hanya `git remote/rev-parse/status/diff --stat` dengan `GIT_OPTIONAL_LOCKS=0` dan `GIT_TERMINAL_PROMPT=0`; tidak menulis worktree atau file. Output sukses: `DIAGNOSTIC=PASS`, `ISSUE_112_REPORT_ID=<id>`, `ISSUE_112_REPORT_VERIFIED=YES`, exit 0. Output gagal: `DIAGNOSTIC=FAILED`, `REASON=...`, `ISSUE_112_REPORT_VERIFIED=NO`, exit 1.
- `activate_bridge_v3_sidecar.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_ACTIVATION_PREFLIGHT` dengan `RESULT=PASS`, `ACTIVATION=BLOCKED`, `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`, dan `V2_LAUNCHER_SHA256`. Output sukses preflight: `BRIDGE_V3_ACTIVATION=BLOCKED`, `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`, `MANAGED_ENTRY=scripts/start_bridge_v3_managed.sh`, `ISSUE_112_PREFLIGHT_REPORT_ID=<id>`, exit 2. Exit 2 adalah hasil yang benar karena aktivasi memang diblokir. Simpan hash launcher untuk dibandingkan di Tahap 6. Jika exit 1, komentar berisi `RESULT=BLOCKED_OR_FAILED` dan `ERROR=...`; berhenti dan catat alasan. Jika gagal sebelum akses GitHub siap, skrip mencetak `ISSUE_112_REPORT=FAILED` tanpa komentar; itu juga kegagalan.
- `verify_bridge_v3_termux_and_report.py`: **LAPOR OTOMATIS** komentar berisi `TESTS_TOTAL`, `TESTS_FAILED`, `RESULT=PASS`/`TEST_FAILED`/`TIMEOUT`, dan `REPORT_DELIVERY` ke Issue #112. Skrip ini hanya menjalankan `tests/test_bridge_v3_hardening.py` di perangkat, bukan seluruh suite 212 tes. Output sukses: `RESULT=PASS`, `TESTS_FAILED=0`, `REPORT_DELIVERY=POSTED_TO_ISSUE_112`, exit 0 (exit code tes). Jika tes lulus tetapi laporan gagal dikirim, output berisi `RESULT=REPORT_FAILED`, `REPORT_DELIVERY=FAILED`, dan exit 3.

Berhenti jika ada laporan `FAILED`, `BLOCKED_OR_FAILED`, `TEST_FAILED`, `TIMEOUT`, `REPORT_DELIVERY=FAILED`, `ISSUE_112_REPORT=FAILED`, atau exit code tak terduga (exit 3 berarti tes selesai tetapi laporan gagal dikirim).

## Tahap 4 — Managed start (hanya setelah persetujuan owner)

Pastikan sesi D-Bus/keyring sudah aktif dan `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, `XDG_RUNTIME_DIR` sudah diekspor di shell yang sama.

```bash
bash scripts/start_bridge_v3_managed.sh
```

Hasil yang diharapkan:
- Output: `TASK=bridge_v3_managed_start`, `RESULT=REQUEST_SUBMITTED`, `ISSUE_112_REPORT=PASS`, `ISSUE_112_REPORT_ID=<id>`, `V2_LAUNCHER=UNTOUCHED`, `RUNTIME_VERIFICATION=NOT_PERFORMED`, exit 0.
- **LAPOR OTOMATIS** komentar `BRIDGE_V3_MANAGED_TASK_REQUEST` dengan `RESULT=REQUEST_SUBMITTED` ke Issue #112. `REQUEST_SUBMITTED` hanya berarti tugas dikirim ke Termux, belum berarti supervisor berjalan.
- Berhenti jika `RESULT=BLOCKED` (catat `REASON`, misalnya `TERMUX_RUN_COMMAND_NOT_ENABLED`, `TERMUX_WAKE_LOCK_HELPER_UNAVAILABLE`, `GITHUB_CLI_KEYRING_UNAVAILABLE`, `RUNTIME_ENVIRONMENT_INVALID`), `RESULT=REQUEST_FAILED`, `ISSUE_112_REPORT=FAILED`, atau exit code bukan nol.

Setelah sekitar 30–120 detik, periksa snapshot heartbeat secara read-only dari root repo:

```bash
python -c "import bridge_v3_health as h; s=h.read_snapshot('bridge_v3_health.json'); v=h.health_view(s); print('HEALTH', v['status'], 'AGE_SECONDS', v['age_seconds'])"
python -c "import sys; sys.path.insert(0,'scripts'); import stop_bridge_v3_managed as s; print('SUPERVISOR_RUNNING=' + ('YES' if s._supervisor_is_running() else 'NO'))"
```

Nilai yang diharapkan: `HEALTH HEALTHY` dengan `AGE_SECONDS` <= 120, dan `SUPERVISOR_RUNNING=YES`. Jika file belum ada, snapshot `STALE`/`DEGRADED`, atau `SUPERVISOR_RUNNING=NO`, berhenti. Jangan mengulang loop tanpa batas dan jangan menjalankan `force-stop` Termux.

Setelah heartbeat segar, owner dapat menulis komentar `GROK-CMD: health_check` di Issue #112. Monitor yang berjalan harus membalas laporan health ke Issue #112 secara otomatis. Assistant tidak boleh menulis komentar atas nama owner.

Bukti tambahan: `DEVICE_WAKE_LOCK=ACQUIRED` dan lock `.bridge-v3-supervisor.lock` yang dipegang supervisor. Karena `RUN_COMMAND_BACKGROUND=true`, stdout supervisor mungkin tidak terlihat di shell; bukti utama adalah snapshot segar, lock dipegang, notifikasi wake lock Termux, dan tidak ada `MONITOR_RESTART` berulang di log yang tersedia.

## Tahap 5 — Managed stop (hanya setelah persetujuan owner)

```bash
python scripts/stop_bridge_v3_managed.py
```

Hasil yang diharapkan:
- **LAPOR OTOMATIS** komentar `BRIDGE_V3_MANAGED_TASK_STOP` dengan `RESULT=REQUESTED`, `ALREADY_REQUESTED`, atau `NOT_RUNNING` ke Issue #112, serta `TARGET=BRIDGE_V3_SUPERVISOR_ONLY` dan `V2_LAUNCHER=UNTOUCHED`.
- Berhenti jika laporan `RESULT=BLOCKED`, `ISSUE_112_REPORT=FAILED`, atau exit code bukan nol.

Tunggu sekitar 15 detik (poll supervisor 2 detik dan grace stop child 10 detik), lalu verifikasi secara read-only dari root repo:

```bash
python -c "import sys; sys.path.insert(0,'scripts'); import stop_bridge_v3_managed as s; print('SUPERVISOR_RUNNING=' + ('YES' if s._supervisor_is_running() else 'NO'))"
python -c "import bridge_v3_health as h; s=h.read_snapshot('bridge_v3_health.json'); v=h.health_view(s); print('HEALTH', v['status'], 'AGE_SECONDS', v['age_seconds'])"
```

Nilai yang diharapkan: `SUPERVISOR_RUNNING=NO` dan `HEALTH STOPPED` (atau `STALE` jika snapshot sudah lebih dari 120 detik). Supervisor mencetak `SUPERVISOR=STOPPED` dan `DEVICE_WAKE_LOCK=RELEASED` ke stdout task background jika output itu terlihat. Tidak ada perintah yang menghentikan Termux secara global atau menyentuh V2. Jika alat `ps` tersedia, pastikan tidak ada proses `bridge_agent_v3_candidate.py` yang tersisa.

## Tahap 6 — Bukti penutup dan kompatibilitas V2

1. Pastikan checkout masih bersih. File runtime V3 (`bridge_v3_health.json`, `bridge_v3.log`, `bridge_v3_last_comment.txt`, ledger, spool, lock, dan stop marker) sudah di-ignore lewat `.gitignore`; jangan menghapus file state secara manual. Lalu ulangi preflight read-only untuk membandingkan hash launcher:

```bash
python scripts/activate_bridge_v3_sidecar.py
```

Exit 2 tetap hasil yang benar. Hash `V2_LAUNCHER_SHA256` harus sama dengan Tahap 3. Jika muncul `TRACKED_WORKTREE_NOT_CLEAN`, periksa file lokal lain dan jangan reset/clean. Jangan mengubah file launcher V2.
2. Pastikan Bridge V2 yang sudah berjalan tetap berjalan dan tidak di-restart oleh V3.
3. Kumpulkan penanda laporan Issue #112: `BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC`, `BRIDGE_V3_ACTIVATION_PREFLIGHT`, laporan tes, `BRIDGE_V3_MANAGED_TASK_REQUEST`, balasan `health_check`, dan `BRIDGE_V3_MANAGED_TASK_STOP`.
4. Baru setelah semua bukti lengkap, owner memutuskan apakah Bridge V3 dinyatakan aktif untuk operasi.

## Blocker manual owner

| Blocker | Tindakan manual owner | Status |
|---|---|---|
| PR #130 duplikat | Tutup tanpa merge setelah instruksi owner | BELUM |
| Urutan merge | Merge PR #132 lalu PR #131 | BELUM |
| Checkout `main` bersih | `main` sama dengan `origin/main`; tidak ada edit lokal/untracked non-ignored | BELUM |
| Paket `gh`, `dbus`, `gnome-keyring` | Pasang manual di Termux; `gnome-keyring` dari repo `x11` | BELUM |
| Sesi D-Bus | Jalankan dan ekspor `DBUS_SESSION_BUS_ADDRESS`, `XDG_RUNTIME_DIR` di shell yang sama sebelum managed start | BELUM |
| Unlock GNOME Keyring | Unlock manual; tidak ada unlock otomatis saat boot karena PAM/systemd dimatikan | BELUM |
| Kredensial keyring | Pastikan `tokenSource: keyring` dengan `gh auth status ... --no-refresh`; jangan ubah authentication store | BELUM |
| `allow-external-apps` | Set `allow-external-apps = true` di `~/.termux/termux.properties` atau `~/.config/termux/termux.properties`, lalu reload pengaturan Termux | BELUM |
| Helper wake lock dan `am` | Pastikan `termux-wake-lock`, `termux-wake-unlock`, `am` tersedia | BELUM |
| Pengaturan MIUI | Battery unrestricted, autostart, notifikasi Termux, lock di recents | BELUM |
| Uji perangkat dan aktivasi | Jalankan Tahap 1–6 hanya setelah persetujuan owner | BELUM |

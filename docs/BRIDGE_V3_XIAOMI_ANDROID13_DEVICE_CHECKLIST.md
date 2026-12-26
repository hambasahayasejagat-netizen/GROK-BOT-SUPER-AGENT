# Bridge V3 — Checklist Uji Perangkat Xiaomi Android 13 (Termux)

Tanggal: 2026-12-26 (revisi audit kesiapan perangkat). Dokumen ini adalah checklist untuk owner. Tidak ada perintah pada HP yang dijalankan saat checklist ini dibuat. Aktivasi Bridge V3 belum dilakukan.

Aturan keras:
- Jangan mengubah authentication store, Bridge V2, atau launcher V2.
- Jangan menampilkan, menyalin, atau melampirkan nilai token ke Issue #112. Jangan menambahkan `--show-token` pada perintah `gh`.
- Jalankan tahap secara berurutan. Berhenti pada kegagalan pertama.
- Perintah yang ditandai **READ-ONLY** hanya membaca. Langkah pemasangan paket, perubahan properti Termux, start/unlock keyring, dan export environment adalah prasyarat manual owner di luar pemeriksaan read-only.
- Tahap 5 dan seterusnya hanya boleh dijalankan setelah owner menyetujui aktivasi.
- Jangan menjalankan `force-stop` Termux atau menghentikan layanan Termux global.

Setiap tahap yang ditandai **LAPOR OTOMATIS** mengirim komentar berisi `KEY=VALUE` ke Issue #112 dan memverifikasi HTTP 201, ID bilangan bulat positif, isi, serta penulis komentar. Tidak ada token yang dicetak atau dilampirkan. Jika pengiriman gagal, skrip inventaris Tahap 1 tetap mencetak hasil lokal `INVENTORY=PASS` atau `INCOMPLETE`, lalu mencetak `ISSUE_112_REPORT=FAILED`, `REPORT_DELIVERY=FAILED`, dan `ISSUE_112_REPORT_VERIFIED=NO`; status inventaris lokal tidak berarti laporan terkirim. Tahap lain memakai kode kegagalannya masing-masing. Berhenti jika laporan tidak terverifikasi.

## Kondisi STOP wajib

Berhenti segera dan jangan lanjut ke tahap berikutnya jika salah satu kondisi ini terjadi:

1. Laporan Issue #112 gagal: `ISSUE_112_REPORT=FAILED`, `REPORT_DELIVERY=FAILED`, `ISSUE_112_REPORT_VERIFIED=NO`, `ISSUE_112_REPORT=FAILED_OR_TOKEN_UNAVAILABLE`, `RESULT=REPORT_FAILED`, `CHECKOUT_SYNC=REPORT_FAILED`, atau `DIAGNOSTIC=FAILED`. Untuk inventaris Tahap 1, `INVENTORY=PASS`/`INCOMPLETE` hanya menjelaskan hasil pemeriksaan lokal; jika `REPORT_DELIVERY=FAILED` atau `ISSUE_112_REPORT_VERIFIED=NO`, laporan belum terkirim dan wajib STOP.
2. Exit code tidak sesuai: Tahap 3 preflight harus exit 2; skrip lain harus exit 0. Exit 1 atau 3 berarti berhenti.
3. Kunci atau kredensial bermasalah: `GITHUB_CLI_TOKEN_SOURCE_NOT_KEYRING`, `GITHUB_CLI_AUTH_STATE_NOT_SUCCESS`, `GITHUB_CLI_GITHUB_HOST_NOT_ACTIVE`, `GITHUB_CLI_GITHUB_HOST_NOT_UNIQUE`, `GITHUB_CLI_AUTH_ENTRY_INVALID`, `GITHUB_CLI_LOGIN_INVALID`, `GITHUB_CLI_NOT_AVAILABLE`, `GITHUB_CLI_SECURE_STORAGE_STATUS_FAILED`, `GITHUB_CLI_SECURE_STORAGE_STATUS_INVALID`, `GITHUB_CLI_TOKEN_REFRESH_FAILED`, atau `GITHUB_CLI_TOKEN_OUTPUT_INVALID`. Jangan mencoba login ulang, reset, atau mengganti keyring secara otomatis.
4. Checkout tidak aman: `LOCAL_BRANCH_NOT_MAIN`, `TRACKED_WORKTREE_NOT_CLEAN`, `LOCAL_MAIN_NOT_CURRENT`, `WRONG_GIT_REMOTE`, atau `EXISTING_V3_STATE_REQUIRES_RECONCILIATION`.
5. Tes perangkat gagal: `RESULT=TEST_FAILED`, `RESULT=TIMEOUT`, atau `TESTS_FAILED` bukan 0.
6. Managed start tidak terkirim atau diblokir: `RESULT=REQUEST_BLOCKED`, `RESULT=BLOCKED`, atau `RESULT=REQUEST_FAILED`.
7. Setelah managed start: snapshot bukan `HEALTHY` dengan `AGE_SECONDS` <= 120, atau `SUPERVISOR_RUNNING=NO`.
8. Setelah managed stop: `SUPERVISOR_RUNNING=YES`, atau snapshot masih `HEALTHY` setelah masa tunggu.
9. Bridge V2 berhenti, di-restart, atau hash `V2_LAUNCHER_SHA256` berubah.
10. Ada perintah atau skrip yang meminta `force-stop`, stop layanan Termux global, reset/clean git, perubahan launcher V2, atau perubahan authentication store.

Saat STOP: catat tahap, output, dan ID laporan Issue #112 (jika ada). Jangan mengulang loop tanpa batas, jangan memperbaiki dengan reset/clean, dan jangan mengubah authentication store atau launcher V2.

## Mekanisme rollback yang aman

Bridge V3 adalah sidecar tambahan; launcher V2 dan proses V2 tidak pernah diubah. Rollback V3 tidak memerlukan perubahan V2:

1. Hentikan hanya supervisor V3 dengan `python scripts/stop_bridge_v3_managed.py`. Skrip ini menulis marker `.bridge-v3-supervisor.stop` dan tidak memanggil stop layanan Termux global atau `force-stop`.
2. Verifikasi read-only: `SUPERVISOR_RUNNING=NO`; V2 tetap berjalan; hash launcher V2 tidak berubah.
3. Jangan menjalankan `git reset`, `git clean`, `git stash`, atau menghapus file state secara manual. File state runtime V3 sudah di-ignore lewat `.gitignore`.
4. Jika stop gagal atau laporan Issue #112 gagal dikirim, perlakukan sebagai STOP. Jangan mematikan Termux secara global dan jangan menyentuh V2. Ulangi hanya setelah owner menyetujui.
5. Rollback kode V3 dilakukan dengan tidak menjalankan V3 lagi sampai owner memutuskan; V2 tetap memakai launcher dan checkout yang sama.

## Tahap 0 — Keputusan owner (tanpa HP)

1. Pertahankan PR #130, #132, dan #131 dalam status yang ada sampai owner memberi keputusan terpisah. Tidak ada penutupan atau penggabungan otomatis.
2. Pastikan owner sudah membaca `docs/BRIDGE_V3_READY_FOR_ACTIVATION.md` sebelum keputusan uji perangkat.
3. Jangan melakukan perubahan authentication store atau launcher V2 pada tahap ini.

Status: HOLD. PR #130, #132, dan #131 tidak di-merge atau ditutup oleh checklist ini.

## Tahap 1 — Inventaris READ-ONLY di Termux (laporan otomatis ke Issue #112)

Jalankan di sesi Termux biasa, bukan dari Bridge V3, dari root checkout repo di Termux. Skrip `scripts/report_termux_device_inventory.py` tidak memasang paket, tidak mengubah konfigurasi, dan tidak memutasi authentication store. Skrip membaca metadata status autentikasi untuk memastikan `tokenSource=keyring`, lalu meminta token melalui GitHub CLI dengan `--no-refresh` untuk mengirim komentar. Token berada di memori proses selama pengiriman terautentikasi, tetapi tidak dicetak atau dimasukkan ke laporan; opsi `--no-refresh` mencegah rotasi token. Token diakses dari keyring melalui GitHub CLI (`fresh_github_token(no_refresh=True)`) di memori hanya untuk mengirim komentar ke Issue #112; token tidak dicetak atau dimasukkan ke laporan, dan `--no-refresh` mencegah permintaan rotasi token.

```bash
python scripts/report_termux_device_inventory.py
```

Skrip **LAPOR OTOMATIS** komentar `BRIDGE_V3_TERMUX_DEVICE_INVENTORY` berisi `KEY=VALUE` ke Issue #112. Nilai yang diperiksa: `DISTRO` (dari `/etc/os-release`), `DPKG_ARCH` (dari `dpkg --print-architecture`), `GNOME_KEYRING_DAEMON` (`AVAILABLE`/`NOT_FOUND`), `PACKAGE_GH`, `PACKAGE_DBUS`, `PACKAGE_GNOME_KEYRING`, `PACKAGE_TERMUX_TOOLS`, `PKG_MANAGER`, `GH_VERSION`, `GH_VERSION_OK`, `COMMAND_AM`, `COMMAND_GETPROP`, `COMMAND_TERMUX_WAKE_LOCK`, `COMMAND_TERMUX_WAKE_UNLOCK`, `TERMUX_PROPERTIES_TERMUX_DIR`, `TERMUX_PROPERTIES_CONFIG_DIR`, `ALLOW_EXTERNAL_APPS_TERMUX_DIR`, `ALLOW_EXTERNAL_APPS_CONFIG_DIR`, `ALLOW_EXTERNAL_APPS_SOURCE`, `ALLOW_EXTERNAL_APPS`, dan `ALLOW_EXTERNAL_APPS_EFFECTIVE`. Kedua lokasi `termux.properties` diperiksa secara terpisah dan nilai masing-masing dilaporkan. Nilai efektif mengikuti aturan launcher: file `~/.termux/termux.properties` dipakai jika ada, selain itu fallback ke `~/.config/termux/termux.properties`. Konflik `TRUE`/`FALSE` antar-lokasi, duplikasi, symlink, dan nilai tidak valid dilaporkan sebagai `CONFLICT`, `DUPLICATE`, atau `INVALID` dan tidak pernah `PASS`. Skrip mencetak isi inventaris dan `INVENTORY=PASS` atau `INVENTORY=INCOMPLETE` sebelum mencoba pengiriman. Jika pengiriman berhasil, skrip mencetak `ISSUE_112_REPORT_ID=<id>` dan `ISSUE_112_REPORT_VERIFIED=YES` setelah komentar terverifikasi (HTTP 201, ID bilangan bulat positif, body sama, penulis `hambasahayasejagat-netizen`). Jika inventaris lengkap dan laporan terverifikasi, exit 0; jika inventaris belum lengkap tetapi laporan terverifikasi, exit 1. Jika autentikasi atau pengiriman gagal, isi inventaris tetap tampil, disusul `ISSUE_112_REPORT=FAILED`, `REPORT_DELIVERY=FAILED`, `REASON=<kode-terredaksi>`, `ISSUE_112_REPORT_VERIFIED=NO`, dan exit 1. `INVENTORY=PASS` bukan bukti bahwa komentar sudah terkirim; delivery hanya berhasil jika `ISSUE_112_REPORT_VERIFIED=YES`.

Jika skrip tidak dapat dijalankan atau laporan gagal, periksa manual secara read-only (jangan mencetak token):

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
- `allow-external-apps = true` ada di `~/.termux/termux.properties` atau `~/.config/termux/termux.properties`. Launcher memakai lokasi pertama yang ada (`~/.termux/termux.properties`, lalu fallback `~/.config/termux/termux.properties`) dan hanya menerima satu nilai `true`. Jika file pertama ada tetapi tidak memuat pengaturan ini, nilai di file kedua tidak dipakai launcher; skrip tetap melaporkan nilai kedua. Konflik, duplikasi, symlink, atau nilai lain membuat hasil bukan `PASS`. Setelah mengubah file, jalankan `termux-reload-settings`.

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

Nilai yang diharapkan: `state: success`, `active: true`, `login` milik owner, dan `tokenSource: keyring`. Jangan menyalin nilai token.

**Penting — ketersediaan keyring vs lokasi token yang sudah tersimpan:** Secret Service/D-Bus yang aktif tidak otomatis memindahkan kredensial GitHub CLI yang sebelumnya tersimpan di `hosts.yml`. Pada keluaran JSON, `tokenSource` yang menunjuk ke `hosts.yml` berarti kredensial masih berasal dari file konfigurasi; jangan menganggapnya aman hanya karena daemon keyring berjalan. Jika `tokenSource` bukan `keyring`, atau `state` bukan `success`, berhenti pada tahap ini. Jangan menjalankan migrasi secara otomatis.

GitHub CLI saat ini mencoba menyimpan kredensial ke system credential store secara default saat autentikasi/refresh berhasil; jika credential store tidak tersedia atau penyimpanan gagal, CLI dapat fallback ke file teks biasa. Karena itu hasil wajib diverifikasi ulang melalui `tokenSource`; `--secure-storage` pada `gh auth refresh` adalah opsi tersembunyi no-op untuk kompatibilitas. Setelah Secret Service benar-benar berjalan dan terbuka, owner dapat—hanya setelah memberi persetujuan eksplisit untuk perubahan authentication store dan kemungkinan rotasi/refresh token—menjalankan `gh auth refresh --hostname github.com` secara interaktif di sesi D-Bus yang sama. Jangan gunakan `--insecure-storage`. Proses ini dapat membuka alur autentikasi browser/device dan menulis kredensial baru ke keyring. Jika dibatalkan, gagal, atau meminta langkah yang tidak dipahami, STOP; jangan mencoba login ulang/reset secara otomatis. Setelah proses yang disetujui selesai, verifikasi kembali dengan perintah read-only `gh auth status --json hosts --hostname github.com --active --no-refresh`; hanya `tokenSource: keyring` yang dapat melanjutkan Tahap 1.

Jika token saat ini sudah `tokenSource: keyring`, jangan jalankan refresh hanya untuk mengulang proses; lanjutkan hanya setelah `state: success` dan `active: true` terverifikasi.

Catatan: skrip preflight read-only di Tahap 3 (`report_termux_checkout_diagnostics.py` dan `activate_bridge_v3_sidecar.py`) memakai `fresh_github_token(no_refresh=True)`. Kedua perintah `gh auth status` dan `gh auth token` berjalan dengan `--no-refresh`, sehingga preflight tidak merotasi atau menulis token ke authentication store. Jika token sudah kedaluwarsa atau tidak bisa dipakai tanpa refresh, preflight gagal tertutup dengan STOP; owner menanganinya manual di luar sesi ini. Skrip runtime Tahap 3 (`verify_bridge_v3_termux_and_report.py`), Tahap 4, dan Tahap 5 memakai `fresh_github_token()` biasa; sesuai desain, `gh auth token` dapat me-refresh token OAuth setelah owner menyetujui uji. Itu bagian dari runtime V3, bukan perubahan authentication store manual.

Status: **BLOCKED** sampai `tokenSource: keyring` terbukti di HP.

## Tahap 3 — Preflight READ-ONLY dan laporan otomatis

Jalankan dari root repo, pada checkout `main` yang bersih dan sama dengan `origin/main`, tanpa file lokal/untracked lain. Jika checkout tidak di `main` atau kotor, `activate_bridge_v3_sidecar.py` akan menolak dengan `LOCAL_BRANCH_NOT_MAIN` atau `TRACKED_WORKTREE_NOT_CLEAN`.

```bash
python scripts/report_termux_checkout_diagnostics.py
python scripts/activate_bridge_v3_sidecar.py
python scripts/verify_bridge_v3_termux_and_report.py
```

Hasil yang diharapkan:
- `report_termux_checkout_diagnostics.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC` ke Issue #112. Mode read-only untuk checkout dan authentication store: hanya `git remote/rev-parse/status/diff --stat` dengan `GIT_OPTIONAL_LOCKS=0` dan `GIT_TERMINAL_PROMPT=0`; token diambil dengan `fresh_github_token(no_refresh=True)`; tidak menulis worktree, file, atau token. Output sukses: `DIAGNOSTIC=PASS`, `ISSUE_112_REPORT_ID=<id>`, `ISSUE_112_REPORT_VERIFIED=YES`, exit 0. Output gagal: `DIAGNOSTIC=FAILED`, `REASON=...`, `ISSUE_112_REPORT_VERIFIED=NO`, exit 1.
- `activate_bridge_v3_sidecar.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_ACTIVATION_PREFLIGHT` dengan `RESULT=PASS`, `ACTIVATION=BLOCKED`, `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`, dan `V2_LAUNCHER_SHA256`. Preflight ini tidak menjalankan monitor, tidak membuat lock monitor, dan memakai `fresh_github_token(no_refresh=True)` sehingga authentication store tidak ditulis. Output sukses preflight: `BRIDGE_V3_ACTIVATION=BLOCKED`, `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`, `MANAGED_ENTRY=scripts/start_bridge_v3_managed.sh`, `ISSUE_112_PREFLIGHT_REPORT_ID=<id>`, exit 2. Exit 2 adalah hasil yang benar karena aktivasi memang diblokir. Simpan hash launcher untuk dibandingkan di Tahap 6. Jika exit 1, komentar berisi `RESULT=BLOCKED_OR_FAILED` dan `ERROR=...`; berhenti dan catat alasan. Jika gagal sebelum akses GitHub siap, skrip mencetak `ISSUE_112_REPORT=FAILED` tanpa komentar; itu juga kegagalan.
- `verify_bridge_v3_termux_and_report.py`: **LAPOR OTOMATIS** komentar berisi `TESTS_TOTAL`, `TESTS_FAILED`, `RESULT=PASS`/`TEST_FAILED`/`TIMEOUT`, dan `REPORT_DELIVERY` ke Issue #112. Skrip ini hanya menjalankan `tests/test_bridge_v3_hardening.py` di perangkat, bukan seluruh suite 212 tes. Output sukses: `RESULT=PASS`, `TESTS_FAILED=0`, `REPORT_DELIVERY=POSTED_TO_ISSUE_112`, exit 0 (exit code tes). Jika tes lulus tetapi laporan gagal dikirim, output berisi `RESULT=REPORT_FAILED`, `REPORT_DELIVERY=FAILED`, dan exit 3.

Berhenti jika ada laporan `FAILED`, `BLOCKED_OR_FAILED`, `TEST_FAILED`, `TIMEOUT`, `REPORT_DELIVERY=FAILED`, `ISSUE_112_REPORT=FAILED`, atau exit code tak terduga (exit 3 berarti tes selesai tetapi laporan gagal dikirim).

## Tahap 4 — Managed start (hanya setelah persetujuan owner)

Pastikan sesi D-Bus/keyring sudah aktif dan `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, `XDG_RUNTIME_DIR` sudah diekspor di shell yang sama.

```bash
bash scripts/start_bridge_v3_managed.sh
```

Catatan: jika `start_bridge_v3_managed.sh` mencetak `RESULT=BLOCKED` dengan `REASON=TERMUX_PREFIX_NOT_DETECTED` dan exit 2 sebelum Python berjalan, tidak ada laporan Issue #112 karena shell guard ini hanya untuk lingkungan non-Termux. Itu kondisi STOP.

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

Nilai yang diharapkan: `SUPERVISOR_RUNNING=NO` dan `HEALTH STOPPED` (atau `STALE` jika snapshot sudah lebih dari 120 detik). Supervisor mencetak `SUPERVISOR=STOPPED` dan `DEVICE_WAKE_LOCK=RELEASED` ke stdout task background jika output itu terlihat. Tidak ada perintah yang menghentikan Termux secara global atau menyentuh V2. Jika alat `ps` tersedia, pastikan tidak ada proses `bridge_agent_v3_candidate.py` yang tersisa. Tahap ini adalah mekanisme rollback aman untuk V3; lihat bagian "Mekanisme rollback yang aman".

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
| PR #130 duplikat | Tahan; jangan tutup atau merge tanpa keputusan owner | HOLD |
| Keputusan PR | PR #130/#132/#131 tetap open/draft/unmerged sampai keputusan owner | HOLD |
| Checkout `main` bersih | `main` sama dengan `origin/main`; tidak ada edit lokal/untracked non-ignored | BELUM |
| Paket `gh`, `dbus`, `gnome-keyring` | Pasang manual di Termux; `gnome-keyring` dari repo `x11` | BELUM |
| Sesi D-Bus | Jalankan dan ekspor `DBUS_SESSION_BUS_ADDRESS`, `XDG_RUNTIME_DIR` di shell yang sama sebelum managed start | BELUM |
| Unlock GNOME Keyring | Unlock manual; tidak ada unlock otomatis saat boot karena PAM/systemd dimatikan | BELUM |
| Kredensial keyring | Pastikan `tokenSource: keyring` dengan `gh auth status ... --no-refresh`; jangan ubah authentication store | BELUM |
| `allow-external-apps` | Set `allow-external-apps = true` di `~/.termux/termux.properties` atau `~/.config/termux/termux.properties`, lalu reload pengaturan Termux | BELUM |
| Helper wake lock dan `am` | Pastikan `termux-wake-lock`, `termux-wake-unlock`, `am` tersedia | BELUM |
| Pengaturan MIUI | Battery unrestricted, autostart, notifikasi Termux, lock di recents | BELUM |
| Uji perangkat dan aktivasi | Jalankan Tahap 1–6 hanya setelah persetujuan owner | BELUM |
| Preflight read-only/Sidecar bootstrap | Preflight memakai `--no-refresh`; `bootstrap_bridge_v3_sidecar.py` melaporkan `RESULT=BLOCKED` bila preflight exit 2, bukan PASS. | TERVERIFIKASI (mock) |

# Bridge V3 — Audit Kesiapan Termux (Xiaomi Android 13)

Tanggal audit: 2026-12-26. Audit ini hanya memakai kode, tes, dokumentasi, dan pemeriksaan statis. Tidak ada perintah yang dijalankan pada HP, tidak ada aktivasi, tidak ada perubahan authentication store, dan tidak ada perubahan Bridge V2/launcher.

Legenda:
- **TERBUKTI**: terverifikasi dari kode/tes/dokumentasi atau sumber upstream.
- **DIPERKIRAKAN**: masuk akal dari sumber, tetapi bergantung pada konfigurasi perangkat.
- **PERLU UJI PERANGKAT**: harus diverifikasi di HP setelah owner menyetujui.

## 1. GNOME/D-Bus keyring dengan Termux

| Hal | Status | Bukti / catatan |
|---|---|---|
| GitHub CLI memakai Secret Service lewat D-Bus | TERBUKTI | `gh` memakai `zalando/go-keyring` yang mencari Secret Service di D-Bus; tanpa bus/daemon, `gh` jatuh ke `hosts.yml` plaintext. Kode V3 menolak `tokenSource` selain `keyring`. |
| Paket `dbus` dan `gnome-keyring` tersedia di Termux | TERBUKTI | `dbus` 1.16.6 ada di repo utama; `gnome-keyring` 51.1 ada di repo `x11` dan dibangun dengan `-Dpam=false -Dsystemd=disabled`. Perlu `pkg install x11-repo` lalu `pkg install dbus gnome-keyring`. |
| Unlock otomatis saat login | TERBUKTI TIDAK ADA | Karena PAM/systemd dimatikan, keyring harus dijalankan dan di-unlock manual. Tidak ada unlock otomatis saat boot tanpa interaksi. |
| Environment shell sampai ke task RUN_COMMAND | DIPERBAIKI | Sebelumnya `start_bridge_v3_managed.py` hanya memeriksa helper dan mengirim task; environment app-shell Termux dibangun oleh aplikasi Termux, bukan shell pemanggil, sehingga `DBUS_SESSION_BUS_ADDRESS`/`GNOME_KEYRING_CONTROL` tidak terbawa. Sekarang launcher mengirim allowlist environment non-rahasia lewat argumen `--runtime-env` (base64url), dan supervisor hanya menerima key yang diizinkan. |
| Keyring benar-benar unlocked di HP | PERLU UJI PERANGKAT | Jalankan `gh auth status --json hosts --hostname github.com --active`, pastikan `tokenSource: keyring`; uji juga setelah reboot dan setelah layar mati. |

## 2. GitHub CLI

| Hal | Status | Bukti / catatan |
|---|---|---|
| Paket `gh` di Termux | TERBUKTI | Resep Termux saat ini `gh` 2.108.0 (repo utama). |
| Versi minimum untuk `--json hosts` | TERBUKTI | Fitur JSON `gh auth status` tersedia sejak gh 2.81.0; kode V3 memerlukan gh >= 2.81. |
| Perintah yang dipakai | TERBUKTI | `gh auth status --json hosts --hostname github.com --active`, lalu `gh auth token --hostname github.com --user <login>`. Format JSON `hosts.github.com[].state/tokenSource/login` sesuai manual gh. |
| Perilaku refresh token | TERBUKTI | `gh auth status` dan `gh auth token` me-refresh token OAuth yang kedaluwarsa kecuali `--no-refresh`; kode sengaja tanpa timeout pendek agar refresh tidak terputus. Token `ghp_`/`github_pat_` tidak dirotasi otomatis. Preflight dan diagnostik read-only memakai `--no-refresh` sehingga tidak menulis authentication store. |
| Environment `gh` | DIPERBAIKI | Allowlist environment sudah mencakup `PATH`, `HOME`, `PREFIX`, `XDG_RUNTIME_DIR`, `XDG_CONFIG_HOME`, `GH_CONFIG_DIR`, `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, konfigurasi TLS dan locale, serta Android; token env dibuang. |
| Keyring nyata di HP | PERLU UJI PERANGKAT | Perlu login interaktif dengan keyring aktif dan bukti `tokenSource: keyring`. |

## 3. termux-wake-lock dan termux-wake-unlock

| Hal | Status | Bukti / catatan |
|---|---|---|
| Penyedia perintah | TERBUKTI | Kedua perintah berasal dari paket inti `termux-tools` (bukan Termux:API) dan memakai `am startservice ... service_wake_lock`. |
| Preflight managed start | DIPERBAIKI | Launcher sekarang menolak start bila salah satu dari `termux-wake-lock` atau `termux-wake-unlock` tidak ada. Supervisor mengambil wake lock saat mulai dan melepasnya di `finally`. |
| Perilaku di layar mati | DIPERKIRAKAN | Wake lock mencegah CPU deep sleep, tetapi tidak menjamin network tetap penuh atau proses tidak dibunuh OEM. |
| Keberadaan dan hasil di HP | PERLU UJI PERANGKAT | Jalankan `command -v termux-wake-lock termux-wake-unlock`, lalu uji start/stop dan cek notifikasi Termux. |

## 4. allow-external-apps

| Hal | Status | Bukti / catatan |
|---|---|---|
| Properti wajib untuk RUN_COMMAND | TERBUKTI | Termux mewajibkan `allow-external-apps = true` di `~/.termux/termux.properties` untuk `RUN_COMMAND`; perubahan properti berlaku setelah reload/restart Termux. |
| Parser properti | TERBUKTI | Launcher membaca file regular tanpa symlink, ukuran terbatas, dan hanya menerima nilai `true`. |
| Izin `com.termux.permission.RUN_COMMAND` | DIPERKIRAKAN | Dokumentasi Termux menyebut izin ini untuk aplikasi pengirim eksternal; pengiriman dari lingkungan Termux sendiri perlu diuji pada APK Termux di HP. |
| Nilai properti di HP | PERLU UJI PERANGKAT | Periksa isi file dan uji satu kali start setelah `termux-reload-settings`. |

## 5. Keamanan managed start/stop

| Hal | Status | Bukti / catatan |
|---|---|---|
| Managed start hanya V3 | TERBUKTI | Target `bridge_v3_supervisor.py`; tidak menyebut launcher V2 atau `bridge_agent_v2`; environment `am` dibatasi. |
| Preflight sebelum submit | DIPERBAIKI | Sebelum `am startservice`, launcher memeriksa Android/Termux, `allow-external-apps`, kedua helper wake lock, file runtime, dan token keyring yang valid. Kegagalan keyring tidak lagi menyubmit task. |
| Environment task tidak bocor | DIPERBAIKI | Hanya key non-rahasia yang diizinkan diteruskan ke supervisor; `GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, `GH_HOST`, dan API key provider tidak diteruskan. |
| Managed stop hanya V3 | TERBUKTI | Stop memakai lock `.bridge-v3-supervisor.lock` dan marker `.bridge-v3-supervisor.stop`; tidak memanggil stop service Termux global/force-stop. |
| Uji start/stop di HP | PERLU UJI PERANGKAT | Perlu bukti `DEVICE_WAKE_LOCK=ACQUIRED/RELEASED`, supervisor berhenti, tidak ada proses monitor tersisa, dan V2 tetap berjalan. |

## 6. Heartbeat, lock, recovery, laporan Issue #112

| Hal | Status | Bukti / catatan |
|---|---|---|
| Heartbeat | TERBUKTI (tes) | Snapshot `bridge_v3_health.json` dibaca terbatas, regular file, tanpa symlink; nilai non-finite/future ditolak; heartbeat basi/invalid/hilang menghentikan child. Supervisor restart maksimal 3 kali lalu `SUPERVISOR=FAILED_RESTART_LIMIT`. |
| Lock | TERBUKTI (tes) | Lock supervisor dan monitor memakai `flock` non-blocking, file regular, mode 0600. |
| Recovery | TERBUKTI (tes) | Task RUNNING yang terputus tidak dijalankan ulang otomatis dan menjadi `NEEDS_REVIEW`; ledger/quarantine memakai atomic replace, fsync, lock, retry terbatas. |
| Laporan Issue #112 | TERBUKTI (kode/tes) | Start, stop, activator, bootstrap, diagnostics, dan updater memverifikasi ID/body/author komentar. Verifikasi live ke Issue #112 belum dilakukan tanpa aksi perangkat. |
| Uji end-to-end di HP | PERLU UJI PERANGKAT | Perlu komentar `GROK-CMD` health setelah heartbeat segar dan bukti laporan Issue #112 diterima. |

## 7. Kompatibilitas launcher V2

| Hal | Status | Bukti / catatan |
|---|---|---|
| Diff tidak menyentuh V2 | TERBUKTI | Diff `origin/main..HEAD` tidak mengubah `bridge_agent_v2_stage68C_candidate.py`, `bridge_v2_install.py`, launcher, atau file V2 lain. |
| Launcher hanya di-hash | TERBUKTI | Activator membaca `~/.termux/boot/start-grok-bridge` read-only untuk SHA-256; test melarang operasi tulis/hapus/chmod pada launcher. |
| V2 tetap berjalan berdampingan | PERLU UJI PERANGKAT | Perlu bukti setelah managed start/stop bahwa proses dan launcher V2 tidak berubah/berhenti. |

## 8. Dependensi yang belum terpenuhi

| Kebutuhan | Status | Catatan |
|---|---|---|
| Python runtime V3: `requests`, `python-dotenv` | TERBUKTI (lokal/CI) | Diperiksa activator dan digunakan candidate; tersedia di requirements/CI. |
| Dependensi aplikasi penuh: Flask, Pillow pinned commit | TERBUKTI (CI) | Requirements memakai Pillow commit tetap; venv lokal tidak memakai commit tersebut sehingga tes Pillow lokal tidak representatif. |
| `temporalio` | DIPERKIRAKAN TIDAK RELEVAN | Ada di working tree lokal sebagai perubahan tak terkait dan tidak ada di branch/HEAD; bukan dependensi Bridge V3. Jangan di-commit tanpa keputusan owner. |
| `gh` >= 2.81 | PERLU UJI PERANGKAT | Periksa versi dan login keyring di HP. |
| `dbus`, `gnome-keyring` (repo x11) | PERLU UJI PERANGKAT | Tidak terpasang otomatis; perlu pemasangan dan unlock manual oleh owner. |
| `termux-tools`, `git`, akses jaringan | PERLU UJI PERANGKAT | `termux-tools` biasanya sudah ada; verifikasi perintah dan koneksi GitHub. |
| Pengaturan MIUI Xiaomi | PERLU UJI PERANGKAT | Battery unrestricted, autostart, background activity, lock di recents, dan notifikasi Termux. Vendor dapat tetap membunuh proses saat memori rendah. |

## Perbaikan aman yang diterapkan di PR #131

1. `scripts/start_bridge_v3_managed.py`:
   - Memeriksa `termux-wake-unlock` selain `termux-wake-lock`.
   - Memverifikasi token keyring sebelum submit `RUN_COMMAND`; jika gagal, task tidak disubmit.
   - Meneruskan allowlist environment non-rahasia (D-Bus, keyring control, workspace, konfigurasi TLS/locale) ke task supervisor.
   - `_blocked()` selalu mempertahankan alasan blokir asli walau laporan Issue #112 gagal.
2. `bridge_v3_supervisor.py`:
   - Menambahkan parser argumen `--runtime-env` dengan allowlist key dan validasi base64/ukuran.
   - Menambahkan `XDG_RUNTIME_DIR` ke environment monitor.
3. `scripts/bootstrap_bridge_v3_sidecar.py` dan `scripts/activate_bridge_v3_sidecar.py`: menambahkan `XDG_RUNTIME_DIR` ke allowlist environment.
4. Tes regresi ditambahkan di `tests/test_bridge_v3_supervisor.py`.

## Checklist uji perangkat

Langkah owner yang aman, bertahap, dan memakai laporan otomatis ke Issue #112 ada di `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md`. Checklist itu juga memuat daftar blocker manual owner, termasuk pemasangan paket dan unlock GNOME Keyring. Tidak ada perintah checklist yang dijalankan saat audit ini.

## Audit kesiapan perangkat lanjutan — 2026-12-26

Audit ulang checklist dan skrip yang dipakai checklist menemukan dan memperbaiki hal berikut tanpa menjalankan perintah pada HP:

1. **File state runtime V3 tidak di-ignore.** `bridge_v3_health.json`, `bridge_v3.log`, `bridge_v3_last_comment.txt`, `bridge_v3_task_ledger.json` (+ lock/tmp), `bridge_v3_quarantine_spool.json` (+ lock/tmp), `.bridge-v3-monitor.lock`, `.bridge-v3-supervisor.lock`, `.bridge-v3-supervisor.stop`, dan `.bridge-health-*` dibuat di root repo saat V3 berjalan. Sebelumnya file itu terlihat sebagai untracked oleh `git status --porcelain=v1 --untracked-files=all`, sehingga preflight Tahap 6 (`activate_bridge_v3_sidecar.py`) dan updater aman akan gagal `TRACKED_WORKTREE_NOT_CLEAN`. Entri `.gitignore` ditambahkan; tidak ada file state yang di-commit.
2. **Klaim read-only diagnostik diperkuat.** `scripts/report_termux_checkout_diagnostics.py` sekarang menjalankan git dengan `GIT_OPTIONAL_LOCKS=0` dan `GIT_TERMINAL_PROMPT=0`, sehingga `git status`/`git diff --stat` tidak mengambil optional index lock dan tidak menulis worktree.
3. **Poster laporan tidak mengikuti redirect.** `scripts/start_bridge_v3_managed.py`, `scripts/stop_bridge_v3_managed.py`, dan `scripts/verify_bridge_v3_termux_and_report.py` sekarang memakai opener tanpa redirect seperti activator/diagnostik. Ini mencegah header `Authorization` diteruskan ke host redirect. Verifikasi ID/body/author komentar tetap ada.
4. **Pemeriksaan manual `gh` tidak me-refresh token.** Checklist Tahap 2 memakai `gh auth status --json hosts --hostname github.com --active --no-refresh`; tanpa `--no-refresh`, `gh auth status` dapat merotasi token yang hampir kedaluwarsa dan menulis ke authentication store. Checklist juga melarang `--show-token`.
5. **Checklist diperjelas:** memeriksa kedua lokasi `termux.properties` yang diterima launcher dan ketersediaan `am`; menegaskan `verify_bridge_v3_termux_and_report.py` hanya menjalankan `tests/test_bridge_v3_hardening.py`; menambahkan kondisi berhenti `REPORT_DELIVERY=FAILED`, `ISSUE_112_REPORT=FAILED`, `RESULT=TIMEOUT`, `RESULT=REQUEST_FAILED`, exit 1/3; menambahkan verifikasi read-only lock supervisor dan snapshot `STOPPED` di Tahap 5; mencatat bahwa stdout task `RUN_COMMAND_BACKGROUND=true` mungkin tidak terlihat di shell.

Status uji perangkat tidak berubah: semua item keyring/D-Bus, `gh` keyring, wake lock, `RUN_COMMAND`, dan MIUI tetap **PERLU UJI PERANGKAT**.

## Audit final reporting dan failure handling — 2026-12-26

Audit semua skrip pengirim laporan Issue #112 memakai mock tanpa kredensial asli dan tanpa perintah HP:

1. **Verifikasi komentar diperketat.** `start_bridge_v3_managed.py`, `stop_bridge_v3_managed.py`, `verify_bridge_v3_termux_and_report.py`, `report_termux_checkout_diagnostics.py`, `safe_update_bridge_v3_checkout.py`, `bootstrap_bridge_v3_sidecar.py`, `activate_bridge_v3_sidecar.py`, dan `report()` di `bridge_agent_v3_candidate.py` hanya menerima HTTP 201 dengan ID bilangan bulat positif, body sama persis, dan penulis `hambasahayasejagat-netizen`. Sebelumnya verify menerima HTTP 200, start/stop tidak memeriksa status 201, dan beberapa skrip menerima `id` boolean.
2. **Kegagalan tidak lagi mencetak PASS palsu.** Jika laporan gagal diverifikasi: `verify_bridge_v3_termux_and_report.py` mengganti `RESULT=PASS` menjadi `RESULT=REPORT_FAILED` dan keluar 3; `bootstrap_bridge_v3_sidecar.py` mencetak `RESULT=REPORT_FAILED` dan keluar 1; `safe_update_bridge_v3_checkout.py` mencetak `CHECKOUT_SYNC=REPORT_FAILED` dan keluar 1; `start_bridge_v3_managed.py` dan `stop_bridge_v3_managed.py` mencetak `ISSUE_112_REPORT=FAILED` dan keluar 1. `activate_bridge_v3_sidecar.py` sekarang mencetak `ISSUE_112_REPORT=FAILED` juga ketika autentikasi GitHub belum siap.
3. **Error acak tidak membocorkan respons atau token.** Respons non-JSON/UTF-8 tidak valid dipetakan ke kode tetap (`GITHUB_RESPONSE_INVALID`, `ISSUE_112_REPORT_INVALID`). Semua error HTTP/URL/redirect/kredensial memakai kode tetap tanpa nilai token; tidak ada token di stdout, stderr, log, body laporan, atau pesan error.
4. **Mock test ditambahkan** di `tests/test_bridge_v3_reporting_failures.py` untuk jaringan gagal, HTTP error, redirect 302 (ditolak), respons tidak valid, status selain 201, ID boolean, dan token/keyring tidak tersedia pada semua poster laporan. Tes juga memastikan kegagalan laporan monitor V3 tetap menyimpan `report_status=PENDING`, mempertahankan cursor, dan menulis heartbeat `DEGRADED` (`NETWORK_ERROR` atau `MONITOR_ERROR`), bukan `HEALTHY`/`SENT` palsu; retry berikutnya mengirim sekali tanpa menjalankan ulang task.

## Audit kesiapan perangkat final — 2026-12-26

Audit ulang checklist, preflight, managed start/stop, rollback, dan pelaporan Issue #112 terhadap head `ba01ebf` menemukan dan memperbaiki hal berikut tanpa menjalankan perintah pada HP:

1. **Preflight benar-benar read-only untuk authentication store.** `scripts/activate_bridge_v3_sidecar.py` dan `scripts/report_termux_checkout_diagnostics.py` sekarang memakai `fresh_github_token(no_refresh=True)`. `bridge_v3_github_auth.py` meneruskan `--no-refresh` ke `gh auth status` dan `gh auth token`, sehingga preflight dan diagnostik tidak merotasi atau menulis token ke keyring. Jika token tidak valid tanpa refresh, skrip gagal tertutup dan mencetak STOP; tidak ada PASS. Preflight tetap tidak menjalankan monitor dan tidak membuat lock monitor; `activate_bridge_v3_sidecar.py` hanya membaca launcher V2 (hash) dan tidak memanggil `Popen`.
2. **Bootstrap sidecar tidak lagi salah melabeli preflight yang diblokir.** `scripts/bootstrap_bridge_v3_sidecar.py` sebelumnya menganggap exit 2 dari activator sebagai kegagalan. Sekarang exit 2 dengan penanda `BRIDGE_V3_ACTIVATION=BLOCKED` dan `REASON=V3_MANAGED_SUPERVISOR_REQUIRED` dilaporkan sebagai `RESULT=BLOCKED` dengan alasan `SIDECAR_PREFLIGHT_PASSED_ACTIVATION_BLOCKED`, bukan PASS. Exit 1 tetap `SIDECAR_ACTIVATION_FAILED`.
3. **Managed start/stop dan rollback tidak menyentuh V2.** Managed start hanya mengirim `RUN_COMMAND` untuk `bridge_v3_supervisor.py` dengan environment non-rahasia; managed stop hanya menulis `.bridge-v3-supervisor.stop` dan meminta supervisor V3 berhenti. Tidak ada `force-stop`, stop layanan Termux global, perubahan launcher V2, atau perubahan proses V2. Rollback V3 adalah managed stop; langkah dan kondisi STOP ditulis eksplisit di checklist.
4. **Semua skrip Termux melaporkan ke Issue #112 dan hanya menyatakan PASS setelah laporan terverifikasi.** Diperiksa ulang: diagnostics, activator, verify, managed start/stop, safe updater, bootstrap, dan `report()` kandidat. Satu-satunya output `PASS` yang tersisa adalah setelah verifikasi HTTP 201/ID/body/author, atau untuk preflight yang memang diblokir aktivasi. Shell guard `start_bridge_v3_managed.sh` untuk `PREFIX` bukan Termux tidak mengirim laporan (tidak ada Python yang berjalan); guard ini mencetak `RESULT=BLOCKED` exit 2 tanpa PASS dan dicatat sebagai kondisi STOP di checklist.
5. **Checklist diperbarui:** ditambahkan daftar 10 kondisi STOP wajib, bagian "Mekanisme rollback yang aman", catatan preflight `--no-refresh`, catatan shell guard non-Termux, dan status verifikasi mock bootstrap/preflight.

Status uji perangkat tidak berubah: keyring/D-Bus, `gh` keyring, wake lock, `RUN_COMMAND`, MIUI background, managed start/stop, dan stabilitas launcher V2 tetap **PERLU UJI PERANGKAT**.

## Ringkasan status

- **Siap secara repositori/CI**: kode, tes simulasi, dokumentasi, urutan merge `#132 -> #131`. Head PR #131 yang terverifikasi CI saat audit: `ba01ebf` lulus 5/5 check (`Python check` 3.12/3.13/3.14 dan `Bridge V3 candidate checks` 3.12/3.13; run `51950068163` dan `51950068167`). Commit audit kesiapan perangkat final ini menambahkan hardening preflight/bootstrap dan pembaruan checklist; hasil CI-nya ada di head PR #131 saat ini.
- **Belum terbukti**: keyring/D-Bus, `gh` keyring, wake lock/unlock, `RUN_COMMAND`, dan MIUI background behavior di HP.
- **Tetap dilarang sampai verifikasi perangkat lulus**: aktivasi Bridge V3, perubahan launcher V2, perubahan authentication store.

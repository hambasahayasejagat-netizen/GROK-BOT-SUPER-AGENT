# Bridge V3 — Checklist Uji Perangkat Xiaomi Android 13 (Termux)

Tanggal: 2026-12-26. Dokumen ini adalah checklist untuk owner. Tidak ada perintah pada HP yang dijalankan saat checklist ini dibuat. Aktivasi Bridge V3 belum dilakukan.

Aturan keras:
- Jangan mengubah authentication store, Bridge V2, atau launcher V2.
- Jangan menampilkan, menyalin, atau melampirkan nilai token ke Issue #112.
- Jalankan tahap secara berurutan. Berhenti pada kegagalan pertama.
- Tahap 5 dan seterusnya hanya boleh dijalankan setelah owner menyetujui aktivasi.
- Jangan menjalankan `force-stop` Termux atau menghentikan layanan Termux global.

Setiap tahap yang ditandai **LAPOR OTOMATIS** mengirim komentar berisi `KEY=VALUE` ke Issue #112 dan memverifikasi ID, isi, serta penulis komentar. Tidak ada token yang dicetak atau dilampirkan.

## Tahap 0 — Keputusan owner (tanpa HP)

1. Tutup PR #130 tanpa merge. PR #130 duplikat PR #132: tree keduanya sama.
2. Merge PR #132 terlebih dahulu, lalu PR #131.
3. Pastikan owner sudah membaca `docs/BRIDGE_V3_READY_FOR_ACTIVATION.md` dan menyetujui uji perangkat.
4. Jangan melakukan perubahan authentication store atau launcher V2 pada tahap ini.

Status: belum dilakukan. Tidak ada PR yang di-merge atau ditutup.

## Tahap 1 — Inventaris read-only di Termux (manual, tanpa laporan otomatis)

Jalankan di sesi Termux biasa, bukan dari Bridge V3:

```bash
pkg list-installed | grep -E '^(gh|dbus|gnome-keyring|termux-tools)/'
gh --version
command -v termux-wake-lock termux-wake-unlock
grep -n '^[[:space:]]*allow-external-apps' ~/.termux/termux.properties
```

Nilai yang diharapkan:
- `gh` terpasang dan versinya >= 2.81 (`--json hosts` perlu gh >= 2.81; Termux saat ini menyediakan 2.108.0).
- `dbus` dan `gnome-keyring` terpasang. `gnome-keyring` ada di repo `x11`.
- `termux-wake-lock` dan `termux-wake-unlock` ada (dari `termux-tools`).
- `allow-external-apps = true` ada di `termux.properties`. Setelah mengubah file, jalankan `termux-reload-settings`.

Jika paket belum ada, owner dapat memasangnya secara manual:

```bash
pkg install gh dbus termux-tools
pkg install x11-repo
pkg install gnome-keyring
```

Jangan mencetak isi `.env`, token, atau berkas kredensial lain.

Status: **BLOCKED** sampai paket dan properti di atas terverifikasi di HP.

## Tahap 2 — Sesi D-Bus dan unlock GNOME Keyring (manual)

Keyring Termux `gnome-keyring` 51.1 dibangun tanpa PAM/systemd. Keyring tidak unlock otomatis saat boot. Owner harus:
1. Menjalankan sesi D-Bus dan `gnome-keyring-daemon --start --components=secrets` dengan metode yang owner pakai di Termux.
2. Unlock keyring secara manual.
3. Mengekspor `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, dan `XDG_RUNTIME_DIR` di shell sebelum managed start. Launcher hanya meneruskan allowlist non-rahasia ini lewat argumen `--runtime-env`.
4. Memeriksa kredensial yang sudah ada tanpa login ulang dan tanpa mengubah authentication store:

```bash
gh auth status --json hosts --hostname github.com --active
```

Nilai yang diharapkan: `state: success`, `tokenSource: keyring`, dan login yang benar. Jangan menyalin nilai token. Jika `tokenSource` bukan `keyring`, berhenti dan minta keputusan owner. Jangan reset atau mengganti authentication store.

Status: **BLOCKED** sampai `tokenSource: keyring` terbukti di HP.

## Tahap 3 — Preflight read-only dan laporan otomatis

Jalankan dari checkout `main` yang bersih dan sudah memuat PR #132 lalu PR #131:

```bash
python scripts/report_termux_checkout_diagnostics.py
python scripts/activate_bridge_v3_sidecar.py
python scripts/verify_bridge_v3_termux_and_report.py
```

Hasil yang diharapkan:
- `report_termux_checkout_diagnostics.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC` ke Issue #112. Mode read-only; tidak mengubah file.
- `activate_bridge_v3_sidecar.py`: **LAPOR OTOMATIS** komentar `BRIDGE_V3_ACTIVATION_PREFLIGHT` dengan `RESULT=PASS`, `ACTIVATION=BLOCKED`, `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`, dan `V2_LAUNCHER_SHA256`. Exit code 2 adalah hasil yang benar karena aktivasi memang diblokir. Simpan hash launcher untuk dibandingkan di Tahap 6.
- `verify_bridge_v3_termux_and_report.py`: **LAPOR OTOMATIS** komentar berisi `TESTS_TOTAL`, `TESTS_FAILED`, `RESULT=PASS` atau `TEST_FAILED` ke Issue #112.

Berhenti jika ada laporan `FAILED`, `BLOCKED_OR_FAILED`, atau `TEST_FAILED`.

## Tahap 4 — Managed start (hanya setelah persetujuan owner)

```bash
bash scripts/start_bridge_v3_managed.sh
```

Hasil yang diharapkan:
- **LAPOR OTOMATIS** komentar `BRIDGE_V3_MANAGED_TASK_REQUEST` dengan `RESULT=REQUEST_SUBMITTED` ke Issue #112. `REQUEST_SUBMITTED` hanya berarti tugas dikirim ke Termux, belum berarti supervisor berjalan.
- Jika `REQUEST_BLOCKED`, catat `REASON` dari laporan dan berhenti.

Setelah sekitar 30–120 detik, periksa snapshot heartbeat secara read-only:

```bash
python -c "import bridge_v3_health as h; s=h.read_snapshot('bridge_v3_health.json'); v=h.health_view(s); print('HEALTH', v['status'], 'AGE_SECONDS', v['age_seconds'])"
```

Nilai yang diharapkan: `HEALTH HEALTHY` dengan `AGE_SECONDS` <= 120.

Setelah heartbeat segar, owner dapat menulis komentar `GROK-CMD: health_check` di Issue #112. Monitor yang berjalan harus membalas laporan health ke Issue #112 secara otomatis. Assistant tidak boleh menulis komentar atas nama owner.

Bukti tambahan yang dicari di sesi/log Termux: `DEVICE_WAKE_LOCK=ACQUIRED`, supervisor memegang `.bridge-v3-supervisor.lock`, dan tidak ada restart berulang.

## Tahap 5 — Managed stop (hanya setelah persetujuan owner)

```bash
python scripts/stop_bridge_v3_managed.py
```

Hasil yang diharapkan:
- **LAPOR OTOMATIS** komentar `BRIDGE_V3_MANAGED_TASK_STOP` dengan `RESULT=REQUESTED`, `ALREADY_REQUESTED`, atau `NOT_RUNNING` ke Issue #112, serta `TARGET=BRIDGE_V3_SUPERVISOR_ONLY` dan `V2_LAUNCHER=UNTOUCHED`.
- Supervisor berhenti, mencetak `SUPERVISOR=STOPPED`, dan melepas wake lock dengan `DEVICE_WAKE_LOCK=RELEASED`.
- Tidak ada proses `bridge_agent_v3_candidate.py` yang tersisa dan lock supervisor bebas.
- Tidak ada perintah yang menghentikan Termux secara global atau menyentuh V2.

## Tahap 6 — Bukti penutup dan kompatibilitas V2

1. Ulangi preflight read-only untuk membandingkan hash launcher:

```bash
python scripts/activate_bridge_v3_sidecar.py
```

Hash `V2_LAUNCHER_SHA256` harus sama dengan Tahap 3. Jangan mengubah file launcher V2.
2. Pastikan Bridge V2 yang sudah berjalan tetap berjalan dan tidak di-restart oleh V3.
3. Kumpulkan penanda laporan Issue #112: `BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC`, `BRIDGE_V3_ACTIVATION_PREFLIGHT`, laporan tes, `BRIDGE_V3_MANAGED_TASK_REQUEST`, balasan `health_check`, dan `BRIDGE_V3_MANAGED_TASK_STOP`.
4. Baru setelah semua bukti lengkap, owner memutuskan apakah Bridge V3 dinyatakan aktif untuk operasi.

## Blocker manual owner

| Blocker | Tindakan manual owner | Status |
|---|---|---|
| PR #130 duplikat | Tutup tanpa merge setelah instruksi owner | BELUM |
| Urutan merge | Merge PR #132 lalu PR #131 | BELUM |
| Paket `gh`, `dbus`, `gnome-keyring` | Pasang manual di Termux; `gnome-keyring` dari repo `x11` | BELUM |
| Sesi D-Bus | Jalankan dan ekspor `DBUS_SESSION_BUS_ADDRESS`, `XDG_RUNTIME_DIR` sebelum managed start | BELUM |
| Unlock GNOME Keyring | Unlock manual; tidak ada unlock otomatis saat boot karena PAM/systemd dimatikan | BELUM |
| Kredensial keyring | Pastikan `tokenSource: keyring`; jangan ubah authentication store | BELUM |
| `allow-external-apps` | Set `allow-external-apps = true` lalu reload pengaturan Termux | BELUM |
| Helper wake lock | Pastikan `termux-wake-lock` dan `termux-wake-unlock` tersedia | BELUM |
| Pengaturan MIUI | Battery unrestricted, autostart, notifikasi Termux, lock di recents | BELUM |
| Uji perangkat dan aktivasi | Jalankan Tahap 1–6 hanya setelah persetujuan owner | BELUM |

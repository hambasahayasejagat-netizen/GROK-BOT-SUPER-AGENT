# Android Companion — Uji Penerimaan Perangkat

Dokumen ini adalah protokol uji manual untuk Android nyata. Build dan unit test CI **tidak** membuktikan perilaku MediaProjection pada Xiaomi/MIUI.

## Perangkat sasaran

- Xiaomi M2101K6G
- Android 13 / MIUI V140
- Termux dan Flask berjalan pada perangkat yang sama
- Companion dipasang dari APK debug hasil build CI yang sesuai dengan backend

## Prasyarat aman

1. Pastikan Flask lokal aktif dan dashboard Game Vision dapat dibuka dari browser perangkat.
2. Buat pairing token baru dari dashboard tepat sebelum pengujian.
3. Jangan membagikan token pairing, screenshot pribadi, atau log yang berisi kredensial.
4. Mulai observasi hanya setelah pengguna menekan tombol mulai dan menyetujui dialog MediaProjection Android.
5. Pastikan notifikasi foreground terlihat dan tombol Hentikan tersedia.

## Skenario uji

| ID | Langkah | Hasil yang diharapkan | Bukti |
|---|---|---|---|
| A01 | Mulai observasi dengan token valid dan setujui dialog Android | Notifikasi foreground muncul; dashboard menerima frame lokal | Status dashboard dan waktu frame |
| A02 | Masukkan token tidak valid | Companion menolak memulai sesi | Pesan validasi; tidak ada frame |
| A03 | Tolak dialog MediaProjection | Sesi tidak dimulai | Status pembatalan; tidak ada notifikasi sesi aktif |
| A04 | Pindah aplikasi / layar utama selama observasi | Notifikasi tetap terlihat; sesi tidak diam-diam berhenti | Status frame terbaru setelah kembali |
| A05 | Putar perangkat portrait ke landscape lalu kembali | Capture tetap berjalan atau kegagalan ditampilkan jelas; frame tidak rusak/terbalik secara menetap | Dua frame uji dan status dashboard |
| A06 | Tekan Hentikan pada notifikasi | Notifikasi hilang; frame baru berhenti masuk | Timestamp frame tidak bertambah |
| A07 | Tekan Hentikan dari aplikasi Companion | Hasil sama dengan A06 | Notifikasi hilang dan frame berhenti |
| A08 | Cabut izin screen capture melalui kontrol sistem / hentikan proyeksi | Service berhenti dan membersihkan sesi | Notifikasi hilang; tidak ada frame baru |
| A09 | Hentikan Flask saat observasi berlangsung | Kegagalan transport ditampilkan; service berhenti setelah ambang gagal | Pesan notifikasi dan status dashboard |
| A10 | Hidupkan kembali Flask lalu mulai sesi baru dengan token baru | Sesi baru dapat berjalan; token lama tidak dipakai ulang | Frame baru diterima dengan token baru |
| A11 | Kunci layar sebentar lalu buka kembali | Perilaku sesuai kebijakan Android/MIUI; tidak ada klaim sesi aktif jika capture terhenti | Catatan apakah frame berlanjut |
| A12 | Uji sesi beberapa menit | Tidak ada notifikasi sukses yang terus diperbarui setiap detik; frame tetap dibatasi sekitar 1 FPS | Jumlah frame dan notifikasi |

## Kriteria lulus

- Frame hanya dikirim ke endpoint localhost pada perangkat.
- Tidak ada klik otomatis, AccessibilityService, input injection, taruhan, atau kendali game.
- Notifikasi foreground selalu menyediakan cara menghentikan sesi.
- Setelah dihentikan atau izin dicabut, timestamp frame tidak lagi maju.
- Rotasi, background, dan layar terkunci tidak boleh menghasilkan crash atau status aktif palsu.
- Analisis AI tetap manual; penerimaan frame saja tidak memicu Groq atau menambah riwayat analisis.

## Catatan hasil

Isi tanggal, versi APK/commit, dan hasil tiap ID setelah uji benar-benar dilakukan. Gunakan **Belum diuji** sampai ada bukti perangkat. Jika ada kegagalan, catat langkah reproduksi, versi Android/MIUI, dan status Flask tanpa menyertakan token atau data pribadi.

| ID | Status | Catatan |
|---|---|---|
| A01–A12 | Belum diuji | Menunggu penerimaan pada perangkat Xiaomi/MIUI |

# GROK BOT SUPER AGENT

> Ringkasan presentasi proyek, arsitektur, fitur, batas keamanan, dan status pengembangan: [Dokumentasi Presentasi Proyek](docs/PROJECT_PRESENTATION.md).

Asisten AI berbasis web yang memakai Groq API. Nama proyek tetap GROK BOT SUPER AGENT, tetapi model AI saat ini berasal dari Groq agar tidak membutuhkan Grok API berbayar.

## Fitur awal
- Chat AI melalui antarmuka web sederhana.
- API key dibaca dari environment variable `GROQ_API_KEY`.
- Tidak menyimpan API key di source code.
- Tidak menjalankan taruhan atau tindakan game secara otomatis.

## Menjalankan di Termux
1. Pasang Python dan pip.
2. Clone repository ini.
3. Buat environment variable `GROQ_API_KEY` di perangkat (jangan commit file rahasia).
4. Instal dependensi dengan versi yang sama seperti validasi CI:
   `python -m pip install -r requirements.txt -c constraints-ci.txt`
5. Jalankan `python app.py`.
6. Buka `http://127.0.0.1:5000` di browser HP.

File `constraints-ci.txt` mengunci versi langsung dan transitif yang dipakai CI. Gunakan file ini saat instalasi lokal agar hasil instalasi lebih konsisten dengan pengujian. Perbarui pin secara sengaja dan jalankan kembali seluruh tes sebelum mengubahnya.

Contoh mengatur key sementara di Termux:
```bash
export GROQ_API_KEY="ISI_KEY_DI_TERMUX"
```

GitHub Secret `GROQ_API_KEY` hanya tersedia untuk workflow GitHub Actions yang diberi akses; secret itu tidak otomatis masuk ke Termux.

## RollerCoin Game Vision
The dashboard also exposes the initial Android companion pairing protocol:
- **Buat Kode Pasangan Android** creates a random session token valid for five minutes.
- The companion will send one JPEG frame per second to the loopback-only Flask endpoint, with a 2 MB frame limit.
- **Hentikan Observasi** invalidates the pairing token. The last frame remains local.
- **Analisis Frame Terbaru** is a manual action; no frame is sent to Groq automatically.

The Flask receiver, pairing flow, and native Android companion source are now merged into `main` (integration commit `12ff1a917b1d784575afdc95cee3ebf9f5e1be13`). GitHub Actions builds a debug APK artifact retained for 14 days (not a Play Store release). Before installing the companion, update the Termux checkout to the merged backend and verify the local pairing/live-frame endpoints. Follow [`docs/ANDROID_COMPANION_DEVICE_VALIDATION.md`](docs/ANDROID_COMPANION_DEVICE_VALIDATION.md) for the device check.


- Unggah maksimal 10 screenshot per permintaan; format PNG, JPG/JPEG, atau WebP; maksimal 8 MB per gambar.
- File asli disimpan lokal di `game_vision/screenshots` dengan nama acak dan izin privat. Folder `game_vision/` dan `screenshots/` diabaikan Git sehingga gambar dan riwayat tidak masuk commit.
- Upload tidak mengirim gambar ke Groq atau GitHub.
- Tekan **Analisis Screenshot dengan AI** secara manual untuk mengirim satu screenshot terpilih ke Groq Vision. Sistem memilih 10 screenshot terbaru; indeks `0` berarti yang terbaru.
- Model default vision: `qwen/qwen3.8-27b`; dapat diubah melalui `GROQ_VISION_MODEL`. Model chat utama tetap `GROQ_MODEL`.
- Hasil analisis disimpan lokal di `game_vision/history.json`, maksimal 100 entri.
- Dua hasil analisis Game Vision terbaru dapat dipakai chat sebagai konteks historis; model diarahkan agar tidak menganggap data lama sebagai kondisi live.
- Observasi layar langsung tersedia melalui Android Companion: sesi dimulai manual dengan persetujuan MediaProjection Android, frame dikirim ke endpoint loopback lokal, dan analisis AI tetap harus dimulai manual dari dashboard.
- Fitur ini hanya observasi dan analisis. Tidak ada klik otomatis, taruhan, transaksi, atau kendali perangkat. Integrasi kode dan CI tersedia di `main`, tetapi deployment Termux, instalasi APK, pairing, dan penerimaan perangkat harus diverifikasi terpisah.
- Pemrosesan gambar memerlukan Pillow 13 atau lebih baru; versi CI dipatok pada `Pillow==13.0.0` karena audit dependensi menolak versi sebelumnya yang rentan.

## Riset web dan pembelajaran otomatis

- Gunakan bagian **Riset Web dan Pembelajaran Otomatis** pada dashboard untuk mengirim pertanyaan ke endpoint `POST /research`.
- Riset menggunakan Brave Search untuk memperoleh cuplikan sumber, lalu Groq menyusun ringkasan dengan penanda sumber.
- Hasil ringkasan yang lolos pemeriksaan keamanan disimpan otomatis ke `knowledge_base.json`; tidak diperlukan persetujuan per wawasan.
- Chat biasa mencari maksimal tiga wawasan relevan dari basis pengetahuan lokal. Chat biasa tidak melakukan pencarian internet baru secara otomatis.
- Basis pengetahuan dipisahkan dari riwayat chat (`memory.json`) dan fakta profil (`profile_facts.json`).

Untuk mengaktifkan riset web, buat API key melalui akun Brave Search API, lalu atur variabel environment lokal. Jangan menaruh key di source code, file yang di-commit, atau Issue GitHub.

Contoh konfigurasi sementara di Termux:

```bash
export BRAVE_SEARCH_API_KEY="ISI_KEY_BRAVE_DI_TERMUX"
```

`BRAVE_SEARCH_API_KEY` hanya diperlukan untuk riset web. `GROQ_API_KEY` tetap diperlukan untuk menyusun jawaban. Jika key Brave belum tersedia, chat biasa tetap dapat digunakan dan endpoint riset akan mengembalikan status layanan tidak tersedia.

## Konfigurasi
- `GROQ_API_KEY`: wajib.
- `GROQ_MODEL`: opsional, default `openai/gpt-oss-20b`.

Periksa model dan kuota terkini di https://console.groq.com/docs/models.

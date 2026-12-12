# GROK BOT SUPER AGENT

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

## Konfigurasi
- `GROQ_API_KEY`: wajib.
- `GROQ_MODEL`: opsional, default `openai/gpt-oss-20b`.

Periksa model dan kuota terkini di https://console.groq.com/docs/models.

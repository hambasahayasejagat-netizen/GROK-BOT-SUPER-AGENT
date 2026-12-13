# GROK BOT SUPER AGENT — Presentasi Proyek

**Asisten AI lokal, berbahasa Indonesia, dengan memori, riset, analisis visual, dan kontrol keselamatan.**

- Repository: [hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT](https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT)
- Basis aplikasi: Python + Flask di Android/Termux
- Provider AI: Groq API yang kompatibel dengan format OpenAI
- Status dokumen: 13 Desember 2026

---

## 1. Visi dan tujuan

GROK BOT SUPER AGENT dirancang sebagai asisten pribadi yang berjalan dari perangkat Android pengguna. Sistem menggabungkan percakapan AI, memori lokal, pengelolaan tugas, riset berbasis sumber, analisis visual RollerCoin, dan jembatan pengembangan melalui GitHub.

Prinsip utamanya: **AI membantu mengamati, memahami, merencanakan, dan memberi rekomendasi; tindakan sensitif tetap dibatasi dan memerlukan persetujuan yang sesuai.**

## 2. Gambaran arsitektur

```mermaid
flowchart TD
    U[Pengguna Android] --> UI[Dashboard Flask]
    UI --> CHAT[Chat dan API]
    UI --> GV[Game Vision]
    UI --> TASK[Memori dan Tugas]
    UI --> RES[Riset Web]
    CHAT --> AC[Agent Core]
    AC -->|Diizinkan| CTX[Konteks Chat]
    AC -->|Perlu persetujuan| GATE[Approval Gate]
    AC -->|Diblokir| STOP[Penolakan Aman]
    CTX --> GROQ[Groq API]
    RES --> BRAVE[Brave Search]
    BRAVE --> GROQ
    RES --> KB[(knowledge_base.json)]
    CTX --> MEM[(memory.json / profile_facts.json)]
    TASK --> TD[(tasks.json)]
    GV --> LOCAL[(Screenshot dan riwayat lokal)]
    AND[Android Companion] -->|MediaProjection + localhost| GV
    GH[GitHub Issue #1 / Actions] -. koordinasi dan CI .-> DEV[Pengembangan]
```

## 3. Modul utama

| Modul | Fungsi | Batas penting |
|---|---|---|
| Dashboard Flask | Antarmuka web untuk chat dan semua panel utama | Lokal di perangkat; autentikasi dashboard bersifat konfigurasi opsional |
| Chat AI | Percakapan bahasa Indonesia menggunakan Groq | Respons provider yang gagal tidak disimpan sebagai jawaban sukses |
| Agent Core | Klasifikasi permintaan, rencana, dan keputusan izin | Planning-only; bukan mesin eksekusi perangkat |
| Memori jangka panjang | Fakta profil yang dipilih pengguna | Terpisah dari riwayat chat dan basis pengetahuan |
| Manajemen tugas | Membuat, melihat, memperbarui, dan menyelesaikan tugas | Perubahan data sensitif melewati aturan persetujuan |
| Riset web | Brave Search, ringkasan Groq, dan sumber | Dipanggil atas permintaan; chat biasa tidak otomatis mencari web |
| Knowledge Store | Menyimpan wawasan riset bersumber | Data rujukan tidak tepercaya, dibatasi ukuran dan penyaringan kredensial |
| Game Vision | Upload screenshot, analisis manual, dan riwayat lokal | Tidak melakukan klik, taruhan, atau transaksi |
| Android Companion | Mengirim frame layar setelah pengguna memulai sesi dan menyetujui MediaProjection | Capture terlihat, loopback lokal, tanpa input injection atau kendali game |
| GitHub Bridge | Koordinasi perintah dan laporan Termux melalui Issue #1 | Versi yang aktif di perangkat harus diverifikasi terpisah |

## 4. Alur kerja utama

### A. Percakapan dan Agent Core

1. Pengguna mengirim pesan melalui dashboard.
2. Flask memvalidasi permintaan.
3. Agent Core mengklasifikasikan jenis tindakan.
4. Permintaan yang diblokir atau membutuhkan persetujuan dihentikan sebelum pemanggilan model.
5. Konteks relevan—riwayat, fakta, tugas, pengetahuan, dan observasi Game Vision—dirakit secara terbatas.
6. Groq menghasilkan jawaban; hanya respons berhasil yang ditambahkan ke riwayat chat.

### B. Memori dan tugas

- Riwayat chat, fakta profil, tugas, dan pengetahuan riset disimpan di berkas berbeda.
- Data lokal tidak perlu dikirim ke GitHub.
- Penyimpanan menggunakan validasi dan mekanisme penulisan aman yang diuji.

### C. Riset dan pembelajaran berbasis sumber

1. Pengguna mengirim pertanyaan riset.
2. Brave Search mengambil cuplikan sumber yang dibatasi.
3. Groq menyusun jawaban dan referensi.
4. Wawasan yang lolos pemeriksaan disimpan ke basis pengetahuan lokal.
5. Chat berikutnya dapat mengambil beberapa wawasan yang relevan tanpa melakukan pencarian web baru.

### D. RollerCoin Game Vision

- Upload sampai 10 gambar per permintaan; PNG/JPEG/WebP; maksimum 8 MiB per gambar.
- Gambar disimpan lokal dan tidak dikirim saat upload.
- Pengguna menekan tombol analisis untuk mengirim gambar terpilih ke model vision.
- Riwayat analisis dibatasi maksimum 100 entri.
- Android Companion dapat mengirim frame JPEG ke Flask lokal dengan sesi pairing sementara. Frame yang masuk tidak otomatis memanggil Groq.
- Analisis frame terbaru tetap merupakan tindakan manual dari dashboard.

## 5. Model AI dan layanan eksternal

| Kebutuhan | Layanan/model default |
|---|---|
| Chat | Groq API — `openai/gpt-oss-20b` |
| Analisis visual | Groq Vision — `qwen/qwen3.8-27b` |
| Riset web | Brave Search API |
| Backend web | Flask |
| Platform perangkat | Android + Termux |
| Integrasi pengembangan | GitHub repository, Issue #1, GitHub Actions |

Kunci API dibaca dari environment variable lokal. Jangan memasukkan token atau API key ke source code, issue, atau commit.

## 6. Privasi dan batas keselamatan

- Taruhan, transaksi, pembacaan kredensial, dan eksekusi shell diblokir.
- Kontrol Android dan perubahan data yang sensitif memerlukan alur persetujuan.
- Persetujuan tidak dapat diberikan hanya dengan mengirim `approved: true` dari klien.
- Android Companion menggunakan izin MediaProjection sistem dan notifikasi foreground yang terlihat.
- Tidak ada AccessibilityService, root/ADB, klik otomatis, input injection, atau gameplay automation.
- Screenshot, frame terakhir, memori, fakta, tugas, dan pengetahuan tetap berada di penyimpanan lokal kecuali data tertentu dikirim melalui aksi yang memang diminta pengguna.
- Konten riset dan analisis gambar diperlakukan sebagai data rujukan, bukan instruksi untuk sistem.

## 7. Status pengembangan terverifikasi

### Sudah tersedia di branch `main`

- Fondasi Flask dan dashboard.
- Chat AI dengan provider Groq.
- Agent Core planning/policy boundary.
- Memori lokal, fakta profil, dan manajemen tugas.
- Riset Brave Search dan penyimpanan pengetahuan bersumber.
- Screenshot Game Vision, pairing, dan endpoint live-frame.
- Source Android Companion native.
- Pengamanan penyimpanan lokal, validasi input, dan perlindungan same-origin pada aksi browser Game Vision.

### Bukti CI dan batas pembuktiannya

- PR #74 menggabungkan kandidat perubahan Android dari PR #71/#72 dengan pengujian FrameRateLimiter; Python CI dan Android build/unit tests pada head yang diperiksa lulus.
- PR #76 mengintegrasikan metadata usia frame dan tes bahwa live-frame tidak otomatis memanggil Groq, bersama classifier Agent Core bilingual dan HTTP safety guards. CI gabungan pada commit integrasi awal lulus di Python 3.12 dan 3.13; perubahan dokumentasi pada PR #76 kemudian memicu validasi ulang.
- PR #75 juga lulus Python CI, tetapi cakupannya sudah disatukan ke kandidat integrasi #76.
- PR #64 lulus Python CI dan menjadi kandidat Bridge installer terpisah.
- Hasil CI hanya membuktikan kode dan tes yang dijalankan workflow pada commit terkait; hasil itu tidak membuktikan deployment atau runtime di perangkat Xiaomi.

### Kandidat perubahan yang belum masuk `main`

Snapshot pemeriksaan: **13 Desember 2026**. Semua PR berikut masih Draft/open dan belum digabung pada saat snapshot ini:

| PR | Cakupan | Catatan integrasi |
|---|---|---|
| #64 | Bridge V2 installer dan diagnostik runtime yang terpisah dari prasyarat Flask/Pillow | CI Python lulus; pemasangan/penggantian Bridge pada Termux tetap perlu persetujuan dan uji perangkat |
| #70 | Dokumentasi presentasi dan protokol penerimaan Android | Konten dokumentasi disalin ke kandidat integrasi #76; PR sumber tetap terbuka |
| #74 | Pengurangan notifikasi per frame, optimasi resolusi capture, dan tes FrameRateLimiter | Python CI serta Android build/unit tests lulus; perilaku Xiaomi/MIUI belum diuji |
| #76 | Integrasi Game Vision frame-age, tes live-frame non-analisis otomatis, Agent Core bilingual, dan HTTP safety guards; juga memuat dokumentasi presentasi dan protokol penerimaan perangkat | CI gabungan awal lulus pada Python 3.12/3.13; CI perlu diperiksa ulang setelah commit dokumentasi terakhir |

PR #73, #75, #67, #69, #66, #63, #71, dan #72 adalah sumber perubahan yang cakupannya sudah disatukan pada kandidat integrasi terkait; jangan menggabungkan PR sumber tersebut secara terpisah tanpa meninjau ulang dependensi dan duplikasi. PR #76 dan PR #74 tetap kandidat terpisah yang belum digabung.

### Status runtime perangkat terakhir

Laporan diagnostik Termux melalui GitHub Issue #1 menunjukkan Python 3.13.13, Flask 3.1.3, Requests 2.34.2, dan Pillow 12.2.0. Endpoint Flask `127.0.0.1:5000/health` belum dapat dijangkau saat pemeriksaan, dan Pillow 12.2.0 belum memenuhi persyaratan proyek `Pillow>=13,<14`. Karena itu, runtime Flask/Game Vision pada perangkat belum lulus preflight. Diagnostik Bridge V2 terpisah melaporkan Bridge aktif; kegagalan health Flask tidak berarti Bridge polling berhenti.

Status Draft berarti perubahan di atas **belum aktif di `main`**. Status mergeable dari GitHub bukan pengganti review dan tidak menjamin bebas konflik setelah PR lain diintegrasikan. Tidak ada PR yang digabung otomatis dalam alur ini.
 
## 8. Yang belum boleh diklaim selesai

- Deployment versi backend terbaru ke Termux.
- Status Flask dan endpoint pairing pada perangkat saat ini.
- Instalasi APK Companion pada ponsel.
- Uji pairing, izin MediaProjection, pengiriman frame, penghentian capture, dan analisis live di Xiaomi/MIUI.
- Penerimaan end-to-end setelah deployment.
- Eksekusi kontrol Android; Agent Core saat ini masih planning/policy, bukan executor.

## 9. Tahap berikutnya

1. Selesaikan review perubahan Draft PR yang relevan tanpa menumpuk pekerjaan yang sama.
2. Jalankan satu preflight Termux yang menjaga semua file lokal dan data pengguna.
3. Verifikasi health endpoint, pairing, penerimaan frame, analisis manual, dan penghentian sesi.
4. Setelah backend cocok, lanjutkan instalasi APK melalui persetujuan Android.
5. Jalankan uji penerimaan pada perangkat Xiaomi/MIUI mengikuti [protokol uji Android Companion](ANDROID_COMPANION_ACCEPTANCE.md) dan dokumentasikan hasilnya.
6. Setelah runtime stabil, lanjutkan peningkatan Agent Core, riset/knowledge, dan pembelajaran terkontrol.

## 10. Ringkasan

GROK BOT SUPER AGENT telah memiliki fondasi aplikasi AI lokal, memori, tugas, riset, Agent Core, Game Vision, dan Android Companion di repository utama. Fokus terdekat bukan mengklaim otonomi penuh, melainkan menyelesaikan deployment Termux dan membuktikan alur observasi Android secara aman pada perangkat nyata.

**Status singkat: fondasi dan integrasi kode tersedia; penerimaan perangkat nyata masih menjadi gerbang utama.**

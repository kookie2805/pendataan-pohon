# Semarang Tree Inventory – AI Tree Identification System

Aplikasi lokal berbasis Python & Streamlit untuk inventarisasi pohon perkotaan Kota Semarang yang mampu mengolah ratusan hingga puluhan ribu foto survei lapangan (Timemark / GPS Map Camera) secara semiotomatis.

---

## 1. Persyaratan Sistem

- **Sistem Operasi:** Windows 10 atau Windows 11 (64-bit).
- **Python:** Python 3.11 atau versi stabil lebih baru (disertai `pip`).
- **RAM:** Minimal 4 GB (disarankan 8 GB+ untuk puluhan ribu foto).
- **Koneksi Internet:** Diperlukan hanya saat menjalankan identifikasi AI online (Pl@ntNet / Gemini Vision). Seluruh pengelolaan database, OCR watermark, validasi, penomoran, dan ekspor Excel/GIS berjalan **100% lokal (offline)**.

---

## 2. Cara Instalasi

1. Pastikan Python sudah terpasang di Windows.
2. Klik dua kali file **`install.bat`**.
3. Skrip akan otomatis:
   - Memeriksa Python.
   - Membuat virtual environment (`.venv`).
   - Menginstal seluruh library yang dibutuhkan.
   - Membuat file `.env` dari `.env.example`.
   - Menyiapkan seluruh folder penyimpanan (`data/`, `database/`, `logs/`) serta menginisialisasi database SQLite beserta 30+ referensi jenis pohon perkotaan Semarang.
4. Setelah selesai, klik dua kali **`run.bat`** untuk membuka aplikasi langsung di browser (`http://localhost:8501`).

---

## 3. Cara Memperoleh API Key Pl@ntNet

1. Buka [https://my.plantnet.org/](https://my.plantnet.org/) dan buat akun (atau masuk dengan akun yang sudah ada).
2. Buka menu **API Key** pada dasbor akun Anda.
3. Buat atau salin API key Anda (kuota gratis Pl@ntNet biasanya menyediakan hingga 500 permintaan identifikasi per hari).

---

## 4. Cara Memasukkan API Key

Anda dapat memasukkan API key melalui salah satu dari dua cara berikut:

1. **Melalui Antarmuka Aplikasi (Disarankan):**
   - Buka menu **Settings** → tab **API Key & Mode Offline**.
   - Masukkan **Pl@ntNet API Key** lalu klik **Simpan Pengaturan API**.
   - Klik **Uji Koneksi Pl@ntNet API** untuk memastikan kunci aktif.
2. **Melalui File `.env`:**
   - Buka file `.env` di folder aplikasi dan isi baris `PLANTNET_API_KEY=kunci_anda`.

---

## 5. Cara Menggunakan Gemini Vision API (Opsional)

Gemini Vision API bersifat **opsional** untuk membaca karakteristik morfologi (tajuk, daun, batang, kulit batang, bunga, buah) dan membandingkan kandidat spesies dengan Pl@ntNet.

1. Dapatkan API key dari [Google AI Studio](https://aistudio.google.com/apikey).
2. Masukkan pada menu **Settings** → **Gemini Vision API Key**.
3. Saat menjalankan batch pada menu **AI Identification**, centang opsi **Aktifkan Gemini Vision (Opsional)**.
4. Jika hasil Pl@ntNet dan Gemini berbeda, pohon otomatis ditandai **Konflik Identifikasi** agar diperiksa pada halaman validasi.

---

## 6. Cara Upload & Scan Ribuan Foto (Direct Local Folder Access)

Untuk ribuan hingga 20.000+ foto di komputer Windows, **tidak perlu mengunggah satu per satu lewat browser**:

1. Buka menu **Upload Foto** → tab **Akses Folder Lokal (Rekomendasi)**.
2. Klik **Pilih Folder (Explorer)** untuk memilih direktori foto melalui File Explorer Windows (atau tempel path folder).
3. Klik **Cek Isi Folder** untuk melihat jumlah foto per subfolder.
4. Klik **Pindai & Daftarkan Semua Foto**.
   - Foto asli **tidak disalin atau diubah** (menggunakan referensi path lokal).
   - Subfolder otomatis diklasifikasikan menjadi nama ruas jalan dan sisi trotoar (jika disebutkan di nama subfolder).
   - Metadata EXIF & GPS langsung dibaca otomatis.
5. Tersedia pula tab **Upload Foto**, **Import ZIP**, dan **Import Excel Timemark / CSV**.

---

## 7. Cara Ekstraksi Watermark Timemark & Memulai Batch Identification

1. **Ekstraksi Watermark (Opsional / Offline):**
   - Buka menu **Ekstraksi Timemark** lalu klik **Mulai Ekstraksi Watermark OCR**.
   - Prioritas sumber data: **(1) Excel Timemark → (2) EXIF → (3) OCR Watermark → (4) Input Manual**.
   - Perbedaan koordinat > 30 meter antar sumber otomatis ditandai untuk validasi.
2. **Batch Identification AI:**
   - Buka menu **AI Identification**.
   - Pilih target (misalnya *Hanya yang belum diproses*), filter ruas jalan/subfolder, atur concurrency dan rate limit.
   - Tinjau **Estimasi Request API & Durasi** sebelum memulai.
   - Centang persetujuan privasi (salinan foto dikirim tanpa EXIF GPS dan dengan masking area watermark bawah).
   - Klik **Mulai Batch Identification**. Hasil disimpan ke database secara real-time per pohon; jika dihentikan, gunakan bagian **Lanjutkan Batch Terhenti (Resume Checkpoint)**.

---

## 8. Cara Validasi Data & Penomoran

1. **Validasi Pohon:**
   - Buka menu **Validasi Pohon** untuk melihat foto asli, zoom area watermark, kandidat spesies AI, skor asli API, dan referensi pohon Semarang secara berdampingan.
   - Gunakan tombol **Terima & Simpan & Lanjutkan**, pilih kandidat alternatif, ubah spesies, gabungkan/pisahkan beberapa foto dari satu individu pohon, atau gunakan **Bulk Validation** dengan preview & konfirmasi.
   - Mendukung pintasan keyboard: `←` (Sebelumnya), `→` (Berikutnya), `Enter` (Simpan & Lanjutkan).
2. **Pengelompokan & Penomoran:**
   - Buka menu **Pengelompokan dan Penomoran** untuk mengatur arah survei, melakukan **Bulk Edit** ratusan pohon sekaligus, menjalankan **Penomoran Otomatis** (dengan preview), memperbaiki nomor ganda (`78a`, `78b` → `78`, `79`), serta melakukan **Undo** bila diperlukan.

---

## 9. Cara Ekspor Excel & GIS

1. Buka menu **Export Data**.
2. **Excel 8 Sheet:** Pilih keseluruhan atau per ruas jalan (parsial), tentukan apakah thumbnail disertakan atau tidak, lalu klik **Generate File Excel 8 Sheet**.
3. **Template Excel Pengguna:** Unggah file `.xlsx` formulir survei Anda dan petakan kolomnya di tab **Isi Template Excel Pengguna**.
4. **GIS (EPSG:4326):** Ekspor data berkoordinat valid ke format **GeoJSON**, **GeoPackage (.gpkg)**, **KML**, **KMZ**, atau **CSV** untuk dibuka di QGIS, ArcGIS, atau Google Earth.

---

## 10. Cara Backup & Restore Database

1. Buka menu **Settings** → tab **Backup & Restore Database**.
2. Klik **Buat Backup Database Sekarang** untuk menyimpan salinan konsisten di `data/backups/` dan mengunduhnya.
3. Untuk memulihkan data, unggah file `.db` backup pada bagian **Restore Database** (sistem otomatis membuat backup pengaman sebelum restore).

---

## 11. Mengatasi Error Umum

| Kendala | Penyebab & Solusi |
|---|---|
| `API key Pl@ntNet tidak valid (401/403)` | Periksa kembali API key di menu **Settings** atau pastikan tidak ada spasi tambahan di `.env`. |
| `Batas permintaan API tercapai (429)` | Kuota harian/menit Pl@ntNet tercapai. Turunkan *Rate Limit (req/menit)* di **AI Identification** atau lanjutkan keesokan hari via **Resume Checkpoint**. |
| `Mode Offline sedang aktif` | Nonaktifkan centang **Mode Offline** di menu **Settings** untuk menjalankan identifikasi AI online. |
| `Foto tidak ditemukan di disk` | Folder foto lokal dipindahkan/diganti namanya. Kembalikan folder ke path semula atau pindai ulang di **Upload Foto**. |
| `Streamlit tidak terbuka otomatis` | Buka browser secara manual dan kunjungi `http://localhost:8501`. |

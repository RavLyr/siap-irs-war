# Laporan Analisis Lanjutan — Bagian Akademis dan IRS SIAP UNDIP

**Tanggal analisis:** 23 Desember 2026  
**Run rujukan:** `sso-undip-ac-id_d079` (Strix 1.7.0, 23 Des 2026 10:10–10:55 UTC)  
**Target dalam ruang lingkup:** `https://siap.undip.ac.id` (halaman terautentikasi, khususnya area akademis dan IRS) dan alur sesi dari `https://sso.undip.ac.id`  
**Dasar:** Surat Perintah Ethical Pentest SSO No. 2587/UN7.F3.1/AK/XI/2026 (27 November 2026)  
**Akun uji:** akun mahasiswa milik penguji (`<NIM_UJI>`, NIM sengaja disamarkan dalam laporan ini)  
**Sifat pekerjaan:** analisis atas artefak observasi read-only. Tidak ada pengujian aktif, tidak ada payload, tidak ada permintaan lintas akun, dan tidak ada operasi pengubah data akademis yang dijalankan.  
**Redaksi:** seluruh kredensial, token, NIM/nama/NIK mahasiswa, nilai, dan data pribadi lain tidak ditulis di laporan ini. Nilai identifier yang dikutip hanya berupa nama parameter.

> **Cara membaca status temuan.** Laporan ini hasil observasi dan analisis statis. Tidak ada satu pun isu di bawah yang sudah dibuktikan dapat dieksploitasi. Istilah **Kandidat** berarti parameter/alur terlihat di halaman atau JavaScript tetapi perilaku otorisasi server belum diuji; **Teramati** berarti halaman/request pernah terlihat pada walkthrough; **Warisan** berarti klaim laporan pengujian sebelumnya yang belum diverifikasi ulang.

---

## 1. Ringkasan Eksekutif

- **Cakupan bagian akademis:** 12 area halaman/tab (`dashboard`, `profile`, `heregistrasi`, `IRS/KHS/transkrip`, `evaluasi PBM`, `SKPI`, `KKN`, `kalender akademik`, `jadwal kuliah`, `jadwal dosen`, `dokumen mahasiswa`, `absensi scanner`), ditambah notifikasi dan keuangan sebagai penunjang. Seluruhnya diamati dalam keadaan terautentikasi pada akun uji sendiri.
- **Inventaris IRS dan akademis:** 57 entri di `endpoints.json` (55 URL unik) ditambah 47 observasi endpoint/parameter delta dari analisis JavaScript. Semua endpoint pengubah data hanya ditemukan secara statis dan **tidak dipanggil**.
- **Tidak ada temuan aktif baru yang terkonfirmasi.** Yang dapat disimpulkan dari artefak adalah daftar kandidat risiko yang konkret dan prioritas pengujiannya.
- **Kandidat paling penting untuk diuji lebih dulu:** endpoint yang menerima identitas/identifier objek dari klien, yaitu `nim` pada verifikasi transkrip dan kuisioner evaluasi, `id` pada detail nilai dan presensi, `id_dokumen`, `id_mata_kuliah_semester`/`id_trx_mata_kuliah_semester`, `pengajuan`, serta `token` presensi QR. Bila server memakai nilai itu tanpa mengikatnya ke subjek sesi, dampaknya adalah akses lintas mahasiswa (BOLA/IDOR) atau perubahan data akademis.
- **Kandidat kedua:** operasi pengubah data pada IRS (`proses_irs`, `proses_unirs`, `ajax_update_flag_validasi`), dokumen (`hapusDokumen`), evaluasi (`simpan-kuisioner`), dan heregistrasi API (`submit`, `pengajuan_cuti`) yang tidak memperlihatkan token CSRF di HTML/JS halaman SIAP; ditambah cookie sesi SIAP tanpa `Secure`/`SameSite`. Perlindungan CSRF/Origin server belum diuji.
- **Kandidat ketiga:** penegakan aturan bisnis akademik di server (paket mata kuliah prodi, batas SKS, bentrok jadwal, duplikasi, periode pembatalan IRS, status cuti/heregistrasi). UI menampilkan aturan-aturan ini, tetapi belum ada bukti server menolak penyimpangan.
- **Rekonsiliasi penting:** laporan pengujian Agustus 2026 mengklaim IDOR pada `POST /irs/mhs/irs/get_irs` melalui parameter `nim`. JavaScript halaman IRS yang diamati Desember 2026 hanya mengirim `ta`, `smt_ambil`, `smt` — bukan bukti bahwa celah sudah ditambal, karena parameter `nim` tetap dapat dikirim manual ke endpoint yang sama. Status harus diuji ulang.
- **Kontrol yang terlihat baik:** cookie sesi HttpOnly; cookie SSO `HttpOnly; Secure; SameSite=Lax`; HSTS dengan `includeSubDomains`; `X-Frame-Options: SAMEORIGIN`; `X-Content-Type-Options: nosniff`; logout membatalkan sesi SIAP; tidak ada stack trace di halaman error; tidak ada akses data akun lain yang dilakukan.

---

## 2. Dasar, Metode, dan Sumber Bukti

### 2.1 Metode

1. **Observasi terautentikasi (read-only):** walkthrough manual 15 halaman/tab SIAP dengan Chromium headless, login SSO → Microsoft Entra ID → handoff ke SIAP, lalu hanya `GET` halaman dan XHR yang dipicu halaman. Satu-satunya `POST` adalah formulir login SSO.
2. **Ekstraksi halaman:** simpan HTML, daftar heading/tabel/form/input/link, resource, dan inline script setiap halaman.
3. **Analisis statis JavaScript:** 73 bundel JavaScript same-host (70 × HTTP 200, 3 × 404) dan 91 blok `<script>` inline (sekitar 256 KB) dari halaman tersimpan; ekstraksi endpoint, parameter, handler AJAX, dan literasi kunci `localStorage`.
4. **Inventarisasi endpoint:** 57 entri `endpoints.json` + 47 observasi tambahan `js_endpoints_extra.json`; duplikat dan perbedaan metode dicatat.
5. **Analisis lanjutan (dokumen ini):** memetakan halaman → alur data → parameter klien → titik kontrol akses → aturan bisnis → rencana validasi. Tidak ada request baru ke SIAP/SSO dalam tahap ini.

### 2.2 Sumber artefak

| Artefak | Isi | Catatan |
|---|---|---|
| `strix_runs/sso-undip-ac-id_d079/penetration_test_report.md` | Laporan lengkap Strix (English) | Ringkasan umum, 1 temuan MEDIUM filed (credential SSO) |
| `strix_runs/sso-undip-ac-id_d079/coverage.json` | 15 entri cakupan, outcome per surface | Entri 7 = IRS/KHS/Transkrip; entri 8 = halaman fungsional |
| `strix_runs/sso-undip-ac-id_d079/.state/agents.db` | Riwayat perintah dan output agen Strix | Memuat artefak observasi `/workspace/obs` (tidak tersimpan sebagai berkas di host); memuat data mentah/kredensial — jangan dibagikan |
| `strix_runs/sso-undip-ac-id_d079/.state/notes.json` | Catatan analis JS | Mengandung kredensial akun uji — jangan dibagikan |
| `strix_runs/sso-undip-ac-id_d079/vulnerabilities/vuln-0001.md` | Detail temuan MEDIUM | Tidak relevan langsung dengan IRS; konteks saja |
| `LAPORAN_SIAP_STRIX.md` | Ringkasan laporan pertama (Indonesia) | Konteks |
| `REPORT.md` | Laporan pengujian sebelumnya (Agustus 2026) | **Warisan** — klaim belum tentu masih berlaku; memuat PII, jangan disalin |
| `lampiran_endpoint_akademis_irs.csv` | Matriks endpoint akademis/IRS dari laporan ini | Lampiran mesin-terbaca |

### 2.3 Batasan bukti

- **Satu akun, data sendiri.** Tidak ada akun kedua, tidak ada percobaan mengganti `nim`/`id`/`id_dokumen`, dan tidak ada permintaan ke endpoint pengubah data. Karena itu laporan ini berbicara tentang **kandidat**, bukan kerentanan terkonfirmasi.
- **Respons endpoint AJAX IRS tidak terekam.** Endpoint seperti `get_irs`, `get_khs`, `get_detail_nilai`, `get-kuisioner`, `viewDokumen` hanya diketahui dari sumber inline JS. Bentuk respons, kode status, isi data, dan header cache-nya belum dilihat.
- **Sebagian aset pihak pertama/ketiga tidak diambil.** Bundel dari `disk.undip.ac.id`, `cdn.jsdelivr.net`, `hub.undip.cc`, dan `app-log.onwork.dev` tidak diunduh karena di luar allowlist dua host. Logika yang ada di bundel tersebut tidak dianalisis.
- **Di luar ruang lingkup:** `api.siap.undip.ac.id` (disebut dari halaman, tetapi tidak diprobe), `disk.undip.ac.id`, `proxy.undip.ac.id`, `kulon2.undip.ac.id`, `mandala.undip.ac.id`, `forlap.ristekdikti.go.id`, `app-log.onwork.dev`, `hub.undip.cc`, Google Analytics/GTM.
- **Aplikasi seluler dan API publik** tidak dicakup.
- **Nama field dan metode** berasal dari pembacaan statis kode yang diminifikasi; perbedaan kecil (mis. GET vs POST, perilaku default `$.ajax`) sudah dicatat bila ditemukan.

### 2.4 Label bukti yang dipakai

- **TERAMATI** — terlihat pada halaman/request nyata dalam walkthrough (mis. halaman GET, XHR 200).
- **STATIS** — ditemukan di HTML/inline JS/bundel, belum tentu pernah dipanggil.
- **WARISAN** — berasal dari `REPORT.md` Agustus 2026 atau catatan pengujian lama.
- **KANDIDAT** — temuan yang memerlukan pengujian aktif untuk dipastikan.

---

## 3. Peta Halaman Akademis

Seluruh halaman di bawah diakses dengan sesi akun uji sendiri (tidak ada permintaan lintas akun). Data yang tampil adalah data akun uji; rinciannya tidak dicantumkan.

| No | Area | URL | Data/fitur yang terlihat | Kontrol/input klien | Bukti |
|---|---|---|---|---|---|
| 1 | Dashboard | `/pages/mhs/dashboard` | Ringkasan status akademik (semester, status, IPK, SKS), pengumuman universitas/fakultas/departemen, tabel perubahan jadwal pertemuan, widget notifikasi, kartu layanan | `POST /pages/mhs/Dashboard/get_kartu_ptm`; endpoint notifikasi | TERAMATI |
| 2 | Profil (tab dashboard) | `/pages/mhs/dashboard/index/profile?ref=navbarmenu` | Biodata: identitas, fakultas, prodi, angkatan, kontak, alamat; beberapa field disamarkan dan dibuka dengan klik | — | TERAMATI |
| 3 | Notifikasi (penunjang) | `/pages/mhs/dashboard?tab=notification&ref=navbar` | Tabel notifikasi (`Judul, Tanggal, Aksi`) | `GET .../ajax/dt_notifications` (DataTables server-side: `draw, columns[], start, length, search`); `GET .../ajax/notifications` | TERAMATI |
| 4 | Heregistrasi | `/herreg/mhs/home` | Status, riwayat her-registrasi (3 baris), riwayat persetujuan; form persetujuan/aktifasi | Form `#web_form_setaktif` `POST`, hanya `tos_agreed` (checkbox); API v2 dengan Bearer JWT | TERAMATI (halaman) / STATIS (API) |
| 5 | IRS / KHS / Transkrip | `/irs/mhs/irs` | 4 tab: **Buat IRS**, **IRS**, **KHS**, **Transkrip Sementara**; akordeon per semester (Smt 1–3); modal Verifikasi Transkrip dan Detail Nilai; teks aturan prodi, paket matkul, bentrok, pembatalan IRS | Tidak ada form HTML; puluhan handler AJAX inline (lihat §4.1); hidden input `nim` di modal verifikasi | TERAMATI (halaman) / STATIS (AJAX) |
| 6 | Evaluasi PBM | `/evaluasi_perkuliahan/mhs/evaluasi` | Evaluasi PBM Tahun Ajaran 2025 Semester Genap; pilih dosen pengampu; area kuisioner dinamis | `<select name="dosen_pengampu">`; `get-kuisioner` (`nim, id_dosen, id_mks`); `simpan-kuisioner` (`data_jawaban`) | TERAMATI (halaman) / STATIS (AJAX) |
| 7 | SKPI | `/ijazah/mhs/skpi` | Pengajuan Data SKPI; wadah tabel `table_publikasi`, `table_transfer_kredit` | `getModalPengajuan` (`pengajuan, id`); `getDataPt` (`nama_pt`, select2) | TERAMATI (halaman) / STATIS (AJAX) |
| 8 | KKN | `/kkn/mhs/registration/home` | Pesan "tidak terdaftar pada matakuliah KKN pada Tahun Ajaran 2026/2027 Ganjil" | — | TERAMATI |
| 9 | Kalender Akademik | `/kalender_akademik/mhs/kalender_akademik` | Tabel kalender 41 baris (`Kalender, Mulai, Selesai`) | Hidden input `ta`, `smt`; judul halaman berakhiran `| ADMIN` | TERAMATI |
| 10 | Jadwal Kuliah | `/jadwal_mahasiswa/mhs/jadwal/` | Tabel 13 baris (`No, Hari, Matakuliah, Ruangan, Waktu, Sks, Hadir, Aksi`), kalender bulanan, tautan Teams per mata kuliah, tautan `jadwal_ptm` | XHR `POST //jadwal_mahasiswa/mhs/jadwal/get_jadwal` (teramati 200); `POST get_absen` (`id, tipe_mk`) | TERAMATI (halaman & get_jadwal) / STATIS (get_absen) |
| 11 | Jadwal Dosen | `/master_perkuliahan/mhs/penjadwalan/dosen` | Ringkasan jadwal dosen; form pilih dosen; tautan output cetak/xlsx | `<select name="idDosen">`; form `GET #web_toolspanel`; `?output=print`, `?output=xlsx` | TERAMATI (halaman) / STATIS |
| 12 | Dokumen Mahasiswa | `/mahasiswa/mhs/dokumen` | Tabel 1 baris (`Action, Jenis Dokumen, Detail, Status Dokumen`) | `getModalFormDokumen`, `viewDokumen` (`id_dokumen`), `hapusDokumen` (`id_dokumen`) | TERAMATI (halaman) / STATIS (AJAX) |
| 13 | Absensi Scanner | `/master_perkuliahan/mhs/absensi/scanner` | Halaman pemindai QR; Chromium headless gagal membuka kamera ("Requested device not found") | `POST /master_perkuliahan/mhs/absensi/process/` dengan `token` hasil pindai QR | TERAMATI (halaman) / STATIS (endpoint) |

Catatan kecil:
- Halaman kalender diawali judul `KALENDER AKADEMIK - INDEX | ADMIN` meski berada di rute `/mhs/` — kemungkinan label template; tidak ada dampak keamanan yang ditunjukkan.
- URL `get_jadwal` memakai garis miring ganda (`//jadwal_mahasiswa/...`) dan tetap direspons 200 — indikasi sederhana bahwa routing tidak ketat; bukan masalah keamanan dengan sendirinya.
- Halaman KKN, kalender, jadwal dosen, dan dokumen memuat endpoint statis yang tidak dipanggil saat observasi.

---

## 4. Inventaris Endpoint Akademis dan IRS

### 4.1 IRS, KHS, dan Transkrip

Semua path relatif terhadap `https://siap.undip.ac.id`, kecuali ditandai lain. Bukti untuk seluruh tabel di bawah adalah **STATIS** kecuali disebut lain.

| Metode (klaim) | Path | Parameter yang dikirim klien | Sifat | Catatan |
|---|---|---|---|---|
| POST | `/irs/mhs/irs/kartu_transkrip_ajax` | `status` | Baca | Inline JS: `POST` + `status`. Indeks walkthrough mencatat XHR `GET` ke path ini — **metode/parameter perlu dipastikan** |
| GET | `/irs/mhs/irs/kartu_transkrip/terbaik` | — | Baca | Tautan "Terbaik" |
| GET | `/irs/mhs/irs/kartu_transkrip/lengkap` | — | Baca | Tombol "Lengkap" |
| GET | `/irs/mhs/irs/kartu_transkrip/inggris` | — | Baca | Tombol "Inggris" |
| GET | `/irs/mhs/irs/report_pdf` | tidak terlihat | Baca/ekspor | Ditemukan di inline JS; parameter tidak terlihat |
| POST | `/irs/mhs/irs/get_irs` | `ta`, `smt_ambil`, `smt` | Baca | Isian IRS per semester |
| POST | `/irs/mhs/irs/get_khs` | `ta`, `smt_ambil`, `smt` | Baca | KHS per semester |
| POST | `/irs/mhs/irs/get_total_sks` | `ta`, `smt_ambil`, `smt` | Baca | Ringkasan SKS per semester; literal yang terlihat: `(2025,1,1)`, `(2025,2,2)`, `(2026,3,1)` |
| POST | `/irs/mhs/irs/ajax_irs_data_makul_lain` | — (tidak terlihat) | Baca | Daftar mata kuliah lain |
| POST | `/irs/mhs/irs/ajax_irs_data/list` | `include_makul`, `requested_makul` | Baca | DataTables AJAX — metadata/list |
| POST | `/irs/mhs/irs/ajax_irs_data/table` | `include_makul`, `requested_makul` | Baca | DataTables AJAX — baris tabel |
| POST | `/irs/mhs/irs/ajax_irs_data/include_makul_list` | (dikomentari di JS) | Baca | Endpoint ada di JS tetapi tidak aktif |
| GET | `/irs/mhs/irs/ajax_irs_diambil` | `{}` | Baca | Daftar IRS yang sudah diambil |
| POST | `/irs/mhs/irs/get_ruang_irs` | `id_trx_mata_kuliah_semester` | Baca | Info ruang untuk baris jadwal |
| POST | `/irs/mhs/irs/get_pengampu_irs` | `id_trx_mata_kuliah_semester` | Baca | Info dosen pengampu untuk baris jadwal |
| POST | `/irs/mhs/irs/get_verifikasi_transkrip` | `nim` | Baca | Modal "Verifikasi Transkrip" — mengirim `nim` dari klien (hidden field) |
| POST | `/irs/mhs/irs/verifikasi_transkrip` | `nim` | **Tulis (kandidat)** | Nama sama dengan modal; kemungkinan mengajukan/menandai verifikasi; tidak dipanggil |
| POST | `/irs/mhs/irs/ajax_update_flag_validasi` | `flag_validasi` | **Tulis** | Handler `change` pada elemen `.flag_validasi`; nilai dari klien; **tidak dipanggil** |
| POST | `/irs/mhs/irs/proses_irs` | `id_mata_kuliah_semester` | **Tulis** | Handler ambil/isi IRS; **tidak dipanggil** |
| POST | `/irs/mhs/irs/proses_unirs` | `id_mata_kuliah_semester` | **Tulis** | Pasangan `proses_irs` (kemungkinan batalkan/lepas); **tidak dipanggil** |
| POST | `/mahasiswa/mhs/profile/get_detail_nilai` | `id` | Baca | Modal Detail Nilai — identifier record nilai dari klien |

Catatan tambahan dari inline JS:
- Handler `proses_irs`/`proses_unirs` juga memakai nilai yang sama (`id_mata_kuliah_semester`) untuk aksi berbeda; UI menyebut "IRS bisa dibatalkan melalui sidebar" dan menampilkan periode pembatalan 1–15 September 2026.
- Teks aturan di halaman: "Paket matakuliah telah diberlakukan di prodi anda! Anda hanya dapat mengubah matakuliah yang tidak dipaketkan."; "Matakuliah dengan jadwal berhimpitan tidak lagi bentrok"; "Bagi yang merasa IPS / IPK / SKS Kumulatif berbeda ... hubungi operator prodi."
- `get_total_sks` dipanggil dengan tiga kombinasi `ta/smt_ambil/smt`; arti pasti ketiganya belum diverifikasi terhadap server (kemungkinan `ta` = tahun ajaran, `smt_ambil` = semester tempuh, `smt` = semester dalam tahun ajaran).
- Di `localStorage` pernah terlihat kunci `irs_data_<NIM>` dan `dnt_show_<NIM>_*` (nilai tidak dianalisis); artinya ada data IRS yang di-cache di sisi klien dengan NIM sebagai bagian nama kunci.

### 4.2 Endpoint akademis lain (di luar IRS)

| Area | Metode | Path | Parameter | Sifat | Bukti |
|---|---|---|---|---|---|
| Heregistrasi | POST | `/herreg/mhs/home` (form `#web_form_setaktif`) | `tos_agreed` | **Tulis** (form) | STATIS (form ada di halaman) |
| API Heregistrasi | GET | `https://api.siap.undip.ac.id/v2/heregistrasi/status` | — (Bearer JWT) | Baca | STATIS |
| API Heregistrasi | GET | `…/v2/heregistrasi/history` | — (Bearer JWT) | Baca | STATIS |
| API Heregistrasi | POST | `…/v2/heregistrasi/submit` | serialisasi `#web_form_setaktif` (Bearer JWT) | **Tulis** | STATIS |
| API Heregistrasi | DELETE | `…/v2/heregistrasi/pengajuan_cuti` | `id` (query/body tidak jelas) | **Tulis** | STATIS |
| API Heregistrasi | GET | `…/v2/heregistrasi/pengajuan_cuti/{id}` | `id` (approval id) | Baca | STATIS |
| Evaluasi | POST | `/evaluasi_perkuliahan/mhs/evaluasi/ajax/get-kuisioner` | `nim`, `id_dosen`, `id_mks` | Baca | STATIS |
| Evaluasi | POST | `/evaluasi_perkuliahan/mhs/evaluasi/ajax/simpan-kuisioner` | `data_jawaban` (JSON string) | **Tulis** | STATIS |
| SKPI | POST | `/ijazah/mhs/skpi/getModalPengajuan` | `pengajuan`, `id` | Baca | STATIS |
| SKPI | GET | `/ijazah/mhs/skpi/getDataPt` | `nama_pt` | Baca | STATIS |
| Jadwal kuliah | POST | `/jadwal_mahasiswa/mhs/jadwal/get_jadwal` (dipanggil via `//`) | tidak terlihat | Baca | TERAMATI (POST 200) |
| Jadwal kuliah | POST | `/jadwal_mahasiswa/mhs/jadwal/get_absen` | `id`, `tipe_mk` | Baca | STATIS |
| Jadwal kuliah | GET | `/jadwal_mahasiswa/mhs/jadwal/jadwal_ptm` | — | Baca | TERAMATI (link) |
| Jadwal dosen | GET | `/master_perkuliahan/mhs/penjadwalan/dosen` | `idDosen` (select), `output=print|xlsx` | Baca | TERAMATI (halaman) |
| Kalender | GET | `/kalender_akademik/mhs/kalender_akademik` | hidden `ta`, `smt` | Baca | TERAMATI (halaman) |
| Dokumen | GET/POST | `/mahasiswa/mhs/dokumen/getModalFormDokumen` | `id_dokumen` (POST) | Baca | STATIS |
| Dokumen | POST | `/mahasiswa/mhs/dokumen/viewDokumen` | `id_dokumen` | Baca | STATIS |
| Dokumen | POST | `/mahasiswa/mhs/dokumen/hapusDokumen` | `id_dokumen` | **Tulis (hapus)** | STATIS |
| Absensi | POST | `/master_perkuliahan/mhs/absensi/process/` | `token` (teks QR) | **Tulis** | STATIS |
| Dashboard | POST | `/pages/mhs/Dashboard/get_kartu_ptm` | tidak terlihat | Baca | STATIS |

Catatan: `api.siap.undip.ac.id` bukan target yang diprobe; pencantuman di sini karena dipanggil oleh JavaScript halaman akademis. `getDataPt` adalah sumber data select2 untuk daftar perguruan tinggi (kemungkinan enumerasi lokasi pengajuan SKPI, sensitivitas rendah).

---

## 5. Analisis Alur Data

### 5.1 Sesi dan konteks otorisasi

1. Login SSO → Microsoft Entra ID → dashboard SSO → handoff ke SIAP (`/sso/login?t=<btoa(timestamp)>`) → sesi SIAP (`sia_app_session`, `cookiesession1`) dan halaman `/pages/mhs/dashboard`.
2. Halaman SIAP berada di bawah prefiks area `mhs` (`/irs/mhs/...`, `/evaluasi_perkuliahan/mhs/...`, `/mahasiswa/mhs/...`). Prefiks ini hanya penanda rute, bukan bukti adanya otorisasi per objek.
3. Halaman heregistrasi dan keuangan menyematkan `API_ACCESS_TOKEN` (JWT EdDSA, `kid: siap.eddsa`, issuer `siap.undip.ac.id`, scope `["student"]`, berlaku ~1 jam) di HTML. Token dikirim oleh `_ajax_send` sebagai `Authorization: Bearer` ke `api.siap.undip.ac.id`. (Sudah dilaporkan pada laporan pertama.)
4. Tidak terlihat token CSRF pada halaman/JS inline SIAP untuk handler AJAX (bandingkan SSO yang memakai `csrf_sso` + `csrf_cookie_sso`). Tidak ditemukan penambahan header CSRF global pada bundel yang dibaca. Ini **kandidat** yang perlu diuji di server; bisa saja validasi dilakukan via Origin/Referer, token di cookie, atau kebijakan SameSite.

### 5.2 Alur IRS (Buat IRS → verifikasi → KHS → transkrip)

Berdasarkan inline JS `04_irs.html` (statis), alur yang tampak:

1. **Muat halaman** `/irs/mhs/irs`: merender 4 tab, akordeon semester (Smt 1–3 untuk akun uji), modal Verifikasi Transkrip, modal Detail Nilai, serta nilai ringkas SKS per semester (pada akun uji: kosong/0).
2. **Pilih tab IRS/KHS:** `get_total_sks`, `get_irs`, `get_khs` dipanggil per semester dengan `ta`, `smt_ambil`, `smt`.
3. **Tab Buat IRS:**
   - `ajax_irs_data/list` (metadata) dan `ajax_irs_data/table` (baris) mengambil daftar mata kuliah dengan parameter `include_makul`, `requested_makul`.
   - `ajax_irs_data_makul_lain` mengambil katalog mata kuliah lain; `ajax_irs_diambil` mengambil IRS yang sudah diambil.
   - Saat baris dipilih, `get_ruang_irs` dan `get_pengampu_irs` dipanggil dengan `id_trx_mata_kuliah_semester`.
   - Aksi tambah/hapus memanggil `proses_irs` atau `proses_unirs` dengan `id_mata_kuliah_semester`.
4. **Pembatalan/validasi:** teks halaman membatasi pembatalan IRS pada 1–15 September 2026 dan menyebut "IRS bisa dibatalkan melalui sidebar". Perubahan elemen `.flag_validasi` memanggil `ajax_update_flag_validasi` dengan `flag_validasi`.
5. **Transkrip Sementara:** tombol Lengkap/Terbaik/Inggris menuju `/irs/mhs/irs/kartu_transkrip/{lengkap|terbaik|inggris}`; `kartu_transkrip_ajax` (`status`) dan `report_pdf` tersedia; modal Verifikasi Transkrip memuat hidden input `nim` dan memanggil `get_verifikasi_transkrip` / `verifikasi_transkrip` dengan `nim`; modal Detail Nilai memanggil `get_detail_nilai` dengan `id`.

**Titik kendali keamanan yang harus ada di server (tetapi belum diverifikasi):**
- Semua endpoint membaca/menulis harus memakai subjek sesi (`NIM` di sesi) dan **mengabaikan atau memvalidasi** parameter `nim`/`id*` terhadap kepemilikan & hak akses.
- `proses_irs`/`proses_unirs`: validasi pemilik IRS, status periode, status cuti/heregistrasi, kelayakan mata kuliah, batas SKS, jadwal bentrok, duplikasi, dan status validasi.
- `ajax_update_flag_validasi`: hanya peran berwenang (operator/prodi) yang boleh mengubah; dari sisi mahasiswa, perubahan flag ini tidak Semestinya menjadi aksi yang tersedia.
- `verifikasi_transkrip`: hanya boleh mengakses/mengubah record milik pemohon atau yang berhak, dengan kontrol peran.

### 5.3 Alur Heregistrasi melalui API

- Form `#web_form_setaktif` (di `03_herreg.html`) diserialisasi dan dikirim ke `POST https://api.siap.undip.ac.id/v2/heregistrasi/submit` dengan header Bearer memakai `API_ACCESS_TOKEN` dari HTML.
- Endpoint baca: `status`, `history`; endpoint cuti: `pengajuan_cuti/{id}` (GET) dan hapus dengan `DELETE …?id=` (implementasi parameter persisnya belum jelas).
- Risiko yang perlu diuji bila host API diperluas ke ruang lingkup:
  - apakah `id` cuti/approval diperiksa kepemilikannya (BOLA pada `pengajuan_cuti/{id}` dan DELETE),
  - apakah server memverifikasi tanda tangan, issuer, `exp`, `sub`, dan `scope` JWT, serta mengikat `sub` ke resource (bukan hanya memeriksa `scope: student`),
  - apakah token di HTML dapat disalahgunakan lintas origin (CORS) atau lewat XSS.

### 5.4 Alur Evaluasi PBM

- Halaman evaluasi menampilkan form pilih dosen pengampu (`dosen_pengampu`) untuk mata kuliah yang diambil pada semester yang dievaluasi.
- `get-kuisioner` menerima `nim`, `id_dosen`, `id_mks` dari klien — identitas mahasiswa dikirim eksplisit di body, bukan hanya dari sesi. Ini titik kandidat BOLA/IDOR (melihat/mengisi kuisioner mahasiswa lain) dan integritas evaluasi.
- `simpan-kuisioner` menerima `data_jawaban` (JSON string) — perlu validasi struktur, kepemilikan jadwal evaluasi, satu-kali pengisian, dan otorisasi sesi.

### 5.5 Alur Jadwal, Presensi, Dokumen, SKPI, KKN, Kalender

- **Jadwal kuliah:** tabel jadwal + kalender + tautan kelas Teams; `get_jadwal` (POST) teramati 200; `get_absen` menerima `id` dan `tipe_mk` (identifier record yang dikirim klien). Halaman menyediakan tautan "Historis Absensi".
- **Presensi QR:** halaman scanner memuat jsQR; submit ke `master_perkuliahan/mhs/absensi/process/` dengan `token`. Token QR tidak terlihat; properti (satu kali pakai, masa berlaku, ikatan ke sesi/mata kuliah) belum diketahui.
- **Dokumen:** `viewDokumen`/`hapusDokumen` menerima `id_dokumen`. `hapusDokumen` adalah operasi hapus dan tidak punya token CSRF yang terlihat.
- **SKPI:** `getModalPengajuan` menerima `pengajuan` dan `id`; `getDataPt` mengembalikan data perguruan tinggi untuk select2 (berpotensi enumerasi daftar kampus).
- **KKN:** halaman hanya menampilkan pesan ketidakterdaftaran pada akun uji; tidak ada endpoint tambahan terlihat.
- **Kalender akademik:** tabel 41 baris; parameter `ta`, `smt` (hidden input); judul template mencantumkan "ADMIN".
- **Jadwal dosen:** form GET `idDosen`; tautan `?output=print` dan `?output=xlsx`. Perlu dipastikan otorisasi (apakah mahasiswa boleh melihat jadwal semua dosen), validasi `idDosen`, serta keamanan berkas ekspor.

### 5.6 Data di sisi klien dan telemetri

- **`localStorage`:** kunci `id_localstorage`, `irs_data_<NIM>`, `dnt_show_<NIM>_*` — data akademik/IRS di-cache dengan NIM di nama kunci. Dapat dibaca skrip same-origin mana pun.
- **Bearer JWT** di HTML halaman (heregistrasi/keuangan) — dapat dibaca DOM/JS; waktu berlaku ~1 jam; `jti` sama di dua halaman. Berpotensi membuka API `heregistrasi` bila terbaca.
- **Telemetri:** setiap halaman SIAP mengirim `POST https://app-log.onwork.dev/push` berisi `{domain, uri, user:<NIM>, user_group:"mhs", exp, signature}`. Ini mengirim NIM dan URL halaman ke host non-UNDIP pada setiap navigasi. Signing membuat payload tidak mudah dipalsukan, tetapi tetap merupakan pemrosesan data pribadi oleh pihak ketiga.
- **Header keamanan:** HSTS, XFO SAMEORIGIN, nosniff, Referrer-Policy ada; CSP, Permissions-Policy, dan SRI tidak ada. Cookie sesi SIAP HttpOnly tetapi tanpa `Secure`/`SameSite`; cookie SSO lebih ketat.

Semua poin di §5.6 sudah dicatat pada laporan pertama (`LAPORAN_SIAP_STRIX.md`); di sini hanya dikaitkan dengan alur akademis.

---

## 6. Analisis Kontrol Akses, CSRF, dan Logika Bisnis

### 6.1 Identifier yang dikirim klien

| Endpoint | Parameter klien | Identifier yang bisa diubah | Bentuk risiko bila server tidak memeriksa kepemilikan | Status |
|---|---|---|---|---|
| `get_verifikasi_transkrip`, `verifikasi_transkrip` | `nim` (hidden field) | NIM mahasiswa lain | Baca/proses verifikasi transkrip mahasiswa lain | KANDIDAT (STATIS) |
| `get-kuisioner` | `nim`, `id_dosen`, `id_mks` | NIM, id dosen, id MKS | Baca kuisioner mahasiswa lain; enumerasi kelas | KANDIDAT (STATIS) |
| `get_detail_nilai` | `id` | id record nilai | Baca detail nilai mahasiswa lain | KANDIDAT (STATIS) |
| `get_absen` | `id`, `tipe_mk` | id record jadwal/absensi | Baca presensi mahasiswa lain | KANDIDAT (STATIS) |
| `viewDokumen`, `hapusDokumen`, `getModalFormDokumen` | `id_dokumen` | id dokumen | Baca/hapus dokumen mahasiswa lain | KANDIDAT (STATIS) |
| `proses_irs`, `proses_unirs` | `id_mata_kuliah_semester` | id matkul-semester | Ambil/lepas mata kuliah di luar hak/kelas; efek pada IRS milik sendiri atau record lain | KANDIDAT (STATIS) |
| `get_ruang_irs`, `get_pengampu_irs` | `id_trx_mata_kuliah_semester` | id transaksi | Enumerasi ruang/pengampu | KANDIDAT (STATIS, risiko rendah) |
| `getModalPengajuan` | `pengajuan`, `id` | id pengajuan | Baca detail pengajuan SKPI orang lain | KANDIDAT (STATIS) |
| `ajax_update_flag_validasi` | `flag_validasi` | nilai flag | Mengubah status validasi; eskalasi hak | KANDIDAT (STATIS) |
| `api.siap /v2/heregistrasi/pengajuan_cuti/{id}` | `id` | id cuti | Baca/hapus pengajuan cuti orang lain (bila API dalam scope dan token valid) | KANDIDAT (STATIS) |
| `absensi/process/` | `token` | token QR | Replay/pemalsuan presensi | KANDIDAT (STATIS) |
| `master_perkuliahan/.../dosen` | `idDosen`, `output` | id dosen | Enumerasi jadwal dosen; format output tidak dikenal | KANDIDAT (STATIS, rendah) |

Kesimpulan: daftar di atas adalah **permukaan uji BOLA/IDOR utama** pada area akademis. Tidak ada bukti dari observasi ini bahwa server gagal memeriksa; pengujian hanya bisa dipastikan dengan akun uji kedua dan penggantian identifier secara terkendali.

### 6.2 Otorisasi per peran

- Semua rute berada di prefiks `/mhs/` dan ditujukan untuk mahasiswa. Endpoint pengubah data berikut harus dipastikan hanya bisa dipanggil oleh peran yang tepat dan untuk objek miliknya:
  - `proses_irs`, `proses_unirs`, `ajax_update_flag_validasi`, `verifikasi_transkrip`
  - `hapusDokumen`
  - `simpan-kuisioner`
  - `/herreg/mhs/home` POST dan `v2/heregistrasi/*`
  - `absensi/process/`
- Khusus `ajax_update_flag_validasi`: elemen `.flag_validasi` ada di halaman mahasiswa dan handler-nya langsung mengirim nilai ke endpoint. Ini layak mendapat perhatian pertama karena tampak seperti aksi yang secara fungsional lebih tepat berada di ranah operator/prodi; bila server tidak membatasi peran, mahasiswa dapat mengubah flag validasi IRS.
- Prefiks `/master_perkuliahan/mhs/...` pada halaman absensi dan jadwal dosen tidak boleh dianggap sebagai otorisasi; perlu pengujian akses per peran.

### 6.3 CSRF, cookie, dan header

- **Token CSRF:** tidak ditemukan pada halaman/JS inline SIAP (berbeda dari SSO yang memakai `csrf_sso`). Handler AJAX IRS mengirim hanya parameter bisnis (`id_mata_kuliah_semester`, `flag_validasi`, dll.). Form heregistrasi hanya memuat `tos_agreed`. Ini **kandidat CSRF** untuk endpoint yang autentikasinya cookie sesi (IRS, dokumen, evaluasi); perlu diuji apakah server memeriksa token tersembunyi, Origin/Referer, atau header khusus.
- **Cookie sesi SIAP:** `sia_app_session` dan `cookiesession1` HttpOnly tetapi `Secure` tidak dipasang; `SameSite` tidak terlihat. Browser modern memakai default `Lax` yang memberi mitigasi parsial untuk POST lintas-situs, tetapi aplikasi tidak boleh bergantung pada default browser. HSTS `includeSubDomains` ada (mengurangi risiko downgrade), bukan pengganti atribut cookie.
- **API Bearer:** endpoint API memakai header `Authorization`, sehingga tidak rentan CSRF berbasis form biasa; risikonya berpindah ke XSS/pencurian token, CORS, dan otorisasi objek. `API_ACCESS_TOKEN` di HTML memperbesar dampak XSS.
- **Clickjacking:** XFO `SAMEORIGIN` ada pada halaman; CSP tidak ada.
- **Cache:** header cache respons akademis/AJAX belum diperiksa; data nilai/transkrip sebaiknya `Cache-Control: no-store`.

### 6.4 Aturan bisnis yang harus ditegakkan server (daftar uji)

Dari teks UI dan nama endpoint, aturan berikut tampak dikelola aplikasi; belum ada bukti sisi server menolak pelanggaran:

1. Perubahan IRS hanya pada periode yang ditentukan; pembatalan hanya 1–15 September 2026 (teks halaman); teks "Tidak dalam periode pembatalan IRS" muncul di luar periode.
2. Hanya mata kuliah dalam paket prodi atau mata kuliah yang diizinkan yang dapat diambil; "hanya dapat mengubah matakuliah yang tidak dipaketkan".
3. Bentrok jadwal dan batas SKS harus ditolak server, bukan hanya disembunyikan UI.
4. Duplikasi mata kuliah dan pengambilan ulang mata kuliah yang sudah lulus harus ditolak.
5. Status cuti/heregistrasi dan kelayakan semester harus memengaruhi hak mengisi IRS.
6. Evaluasi PBM harus terikat pada mata kuliah/dosen yang diambil mahasiswa dan periode evaluasi; hanya satu pengisian atau mekanisme revisi yang jelas.
7. Pengajuan cuti (heregistrasi API) harus terikat pada pemiliknya dan status akademik; `id` approval harus kena otorisasi.
8. Presensi QR harus memakai token berumur pendek, sekali pakai, terikat pada mata kuliah/pertemuan dan tidak dapat dipalsukan/di-replay.
9. Pengajuan SKPI dan dokumen harus terikat pada pemilik; hapus hanya oleh pemilik/berwenang.
10. Ekspor `report_pdf` dan `output=print|xlsx` harus mengikuti otorisasi yang sama dengan tampilan halaman.

### 6.5 Rekonsiliasi dengan laporan Agustus 2026

| Klaim laporan lama (`REPORT.md`) | Bukti Desember 2026 | Analisis |
|---|---|---|
| `POST /irs/mhs/irs/get_irs` menerima parameter `nim` dan **IDOR terkonfirmasi** (diuji dengan beberapa NIM, semua 200) | Inline JS sekarang hanya mengirim `ta`, `smt_ambil`, `smt` ke `get_irs`, `get_khs`, `get_total_sks`; tidak ada `nim` di handler yang terlihat | **Belum bisa disimpulkan ditambal.** Parameter `nim` dapat dikirim manual ke endpoint yang sama. Perlu uji ulang (T-03). |
| `POST /irs/mhs/irs/kartu_transkrip_ajax` mengabaikan parameter `nim`, selalu mengembalikan transkrip sesi sendiri | Inline JS: `kartu_transkrip_ajax` memakai `status`; indeks walkthrough mencatat XHR GET; tidak ada respons yang dicatat | Perilaku parameter `nim` belum diuji ulang. Perbedaan GET/POST/`status` perlu diverifikasi. |
| `GET /mahasiswa/mhs/profile/bio?ref=dashboard` menampilkan PII lengkap | Halaman profil diamati menampilkan biodata (dengan masking di beberapa field); bentuk respons kini berbeda | Status PII tidak dinilai ulang dalam laporan ini; jangan menyalin PII. |

**Kesimpulan:** laporan lama tidak boleh dijadikan bukti bahwa celah masih ada atau sudah hilang. Ini adalah dua hal yang perlu diuji ulang secara eksplisit pada fase aktif.

### 6.6 Celah informasi minor dan observasi lain

- `kartu_transkrip_ajax` — metode/parameter tidak konsisten antara indeks walkthrough (GET) dan inline JS (POST, `status`).
- `ajax_irs_data/include_makul_list` masih ada di JS dalam keadaan dikomentari — endpoint mati yang tidak perlu dipertahankan.
- Halaman kalender berjudul `ADMIN`; ini label template, bukan bukti akses admin.
- URL `get_jadwal` memakai `//` ganda; routing menerima, tidak ada dampak yang ditunjukkan.
- `getDataPt` menerima `nama_pt` dan mengembalikan daftar perguruan tinggi (select2) — enumerasi ringan; pastikan tidak membocorkan data pengajuan orang lain.
- `get_jadwal` hanya teramati 200 tanpa parameter; pastikan tidak menerima identitas mahasiswa lain lewat parameter tambahan.
- Tidak ada source map first-party; 4 source map vendor ada di host SSO.
- 3 bundel JS same-host mengembalikan 404 (aset theme tidak lengkap); tidak ada dampak keamanan.
- `composer.json`/`composer.lock` dapat diakses publik di kedua host (dilaporkan pada laporan pertama) — relevan sebagai jalan untuk memetakan versi framework yang memproses endpoint akademis ini, tetapi tidak ada pengecekan CVE yang dilakukan di sini.

---

## 7. Daftar Kandidat Temuan dan Keyakinan

Prioritas di bawah adalah prioritas **validasi**, bukan penilaian risiko final. Tidak ada isu yang sudah naik ke status temuan terkonfirmasi.

| ID | Kandidat | Dasar | Keyakinan bukti | Dampak bila terkonfirmasi | Prioritas validasi |
|---|---|---|---|---|---|
| K-01 | BOLA/IDOR pada verifikasi transkrip melalui `nim` (dua endpoint: get & verifikasi) | Inline JS + hidden field `nim` | Tinggi (param ada); sedang (dampak) | Baca/ubah status verifikasi transkrip mahasiswa lain | **P1** |
| K-02 | BOLA/IDOR pada `get_detail_nilai` (`id`) | Inline JS | Sedang | Baca nilai mahasiswa lain | **P1** |
| K-03 | BOLA/IDOR / manipulasi pada `proses_irs`/`proses_unirs` (`id_mata_kuliah_semester`) dan `ajax_update_flag_validasi` | Inline JS; aturan UI | Sedang | Mengubah IRS/flag validasi; integritas akademik | **P1** |
| K-04 | IDOR `get-kuisioner` (`nim,id_dosen,id_mks`) dan integritas `simpan-kuisioner` | Inline JS | Sedang | Akses kuisioner mahasiswa lain; input evaluasi palsu | **P1** |
| K-05 | Tidak ada token CSRF terlihat pada endpoint tulis berbasis cookie SIAP | HTML/JS + flag cookie | Sedang | Aksi lintas-situs atas nama korban (bila tidak ada Origin/SameSite check) | **P1** |
| K-06 | BOLA/IDOR `hapusDokumen`/`viewDokumen` (`id_dokumen`); `getModalFormDokumen` | Inline JS | Sedang | Baca/hapus dokumen mahasiswa lain | **P2** |
| K-07 | Otomatisksi `ajax_update_flag_validasi` oleh peran mahasiswa | Inline JS (handler di halaman mhs) | Sedang (peran server belum diuji) | Perubahan status validasi IRS | **P1** (gabung K-03) |
| K-08 | IDOR `get_absen` (`id`, `tipe_mk`) / manipulasi presensi QR (`token`) | Inline JS | Sedang | Baca presensi lain; absen palsu/replay | **P2** |
| K-09 | Penegakan aturan bisnis IRS hanya di UI (paket prodi, SKS, bentrok, duplikat, periode) | Teks UI + inline JS | Rendah–sedang (belum ada bukti pelanggaran) | Ambil matkul di luar hak / melewati batas | **P2** |
| K-10 | Celah lama `get_irs` IDOR `nim` belum terverifikasi status perbaikannya | WARISAN + inline JS baru | Sedang (status tidak diketahui) | Akses IRS mahasiswa lain | **P1** (uji ulang) |
| K-11 | Token API heregistrasi (JWT) di HTML; otorisasi `pengajuan_cuti/{id}` & CORS API belum diuji | Inline JS + halaman | Sedang; API di luar scope asli | Akses/ubah heregistrasi & cuti bila token/ID disalahgunakan | **P2** (perluas scope) |
| K-12 | Cookie sesi SIAP tanpa `Secure`/`SameSite`; cache header respons akademis belum dicek | Header respons (laporan pertama) | Tinggi (observasi) | Risiko penyadapan/CSRF; cache berisi data pribadi | **P2** |
| K-13 | NIM + URL halaman dikirim ke telemetri pihak ketiga; data di localStorage | Inline JS | Tinggi (observasi) | Privasi; paparan data ke skrip pihak ketiga/XSS | **P2** |
| K-14 | Enumerasi ringan `getDataPt`; judul ADMIN; URL ganda; endpoint komentar; `output` dosen | Observasi | Tinggi (fakta) | Rendah | **P3** |

---

## 8. Rencana Validasi Aktif (Usulan, Belum Dijalankan)

Semua pengujian di bawah memerlukan otorisasi terpisah untuk fase aktif, akun uji kedua yang sah (bukan akun mahasiswa nyata), koordinasi dengan pengelola prodi bila menyentuh data IRS, serta lingkungan/waktu yang tidak mengganggu perkuliahan. Pengujian harus memakai aksi yang dapat dikembalikan atau dibatasi pada akun uji. Tidak ada langkah di bawah yang dijalankan dalam run ini.

### T-01 — Baseline respons endpoint baca
- Dengan sesi akun uji, panggil endpoint baca (`get_irs`, `get_khs`, `get_total_sks`, `kartu_transkrip_ajax`, `get_detail_nilai`, `get-kuisioner`, `viewDokumen`, `get_absen`, `get_jadwal`) memakai parameter standar halaman. Catat status, header, bentuk respons, dan apakah respons memuat `nim`/`id` objek.
- Harapan aman: data hanya milik sesi; `nim`/`id` yang diminta dicocokkan dengan subjek sesi.

### T-02 — BOLA/IDOR objek baca (akun uji A dan B)
- Siapkan akun uji kedua (B) dan catat identifier milik B dari sesi B sendiri (record nilai, id_dokumen, id absensi, id pengajuan, dsb.).
- Dari sesi A, ganti parameter `nim`/`id`/`id_dokumen`/`pengajuan` dengan identifier B pada `get_verifikasi_transkrip`, `get_detail_nilai`, `get-kuisioner`, `get_absen`, `viewDokumen`, `getModalPengajuan`.
- Kriteria aman: respons 403/404 atau tidak memuat data B. Respons 200 berisi data B = temuan terkonfirmasi.
- Uji negatif: identifier fiktif, negatif, sangat besar, tipe salah; pastikan tidak ada stack trace/error SQL dan tidak ada fallback ke data acak.

### T-03 — Uji ulang IDOR `get_irs` (warisan)
- Dari sesi A: `POST /irs/mhs/irs/get_irs` dengan `ta/smt_ambil/smt` valid + `nim=<NIM B>`, bandingkan dengan `nim=<NIM A>`, dan tanpa `nim`.
- Lakukan juga pada `get_khs`, `get_total_sks`, `kartu_transkrip_ajax` (termasuk parameter `nim` dan `status`), `ajax_irs_diambil`.
- Kriteria aman: parameter `nim` diabaikan/ditolak; hanya data sesi A yang kembali. Respons data B = temuan terkonfirmasi.

### T-04 — CSRF dan Origin pada endpoint tulis
- Dari origins uji (mis. halaman lokal di origin lain), kirim `POST` tanpa header khusus ke endpoint tulis dengan cookie sesi A (hanya jika browser mengirim cookie; periksa atribut SameSite). Uji `Content-Type: application/x-www-form-urlencoded`, `multipart/form-data`, dan `text/plain`.
- Endpoint sasaran (aksi reversible pada akun uji): `proses_irs`/`proses_unirs` (tambah/lepas mata kuliah uji pada periode yang diizinkan koordinasi), `ajax_update_flag_validasi` (hanya dengan persetujuan operator, lalu kembalikan), `simpan-kuisioner` (kuisioner periode yang dapat diisi), `hapusDokumen` (dokumen sekali pakai yang diunggah khusus), `POST /herreg/mhs/home`, `POST /v2/heregistrasi/submit`, `DELETE /v2/heregistrasi/pengajuan_cuti` (hanya bila ada cuti uji).
- Periksa apakah server memeriksa token CSRF, Origin, atau Referer; catat respons.
- Kriteria aman: permintaan lintas-origin tanpa token ditolak (403) — bukan hanya karena default browser.

### T-05 — Otorisasi peran dan sesi
- Panggil setiap endpoint tulis tanpa sesi → harus 302/401/403 tanpa aksi.
- Panggil dari sesi mahasiswa dengan `flag_validasi` diubah (hanya di lingkungan uji) → bila server menerima, konfirmasi dampak ke data IRS dan kemungkinan eskalasi.
- Bila tersedia akun peran lain (operator/prodi), uji apakah endpoint mahasiswa menolak peran tersebut dan sebaliknya.
- Uji `ajax_update_flag_validasi` apakah nilai berubah untuk record lain (jika endpoint tidak menerima id record, cek record mana yang berubah).
- Periksa respon endpoint tulis terhadap metode lain (`GET`, `PUT`), parameter duplikat, dan body kosong.

### T-06 — Aturan bisnis IRS dan evaluasi
- Dari akun uji, kirim `proses_irs` dengan `id_mata_kuliah_semester` yang: (a) di luar paket prodi, (b) dari semester berbeda, (c) sudah lulus/duplikat, (d) membuat total SKS melewati batas, (e) bentrok jadwal; catat apakah server menolak.
- Uji pengisian IRS di luar periode (bila memungkinkan secara teknis tanpa mengganggu data nyata — gunakan koordinasi operator) dan `proses_unirs` setelah IRS diproses.
- Uji `simpan-kuisioner` ganda, `data_jawaban` tidak valid/berlebihan, `id_dosen`/`id_mks` bukan milik mahasiswa, dan evaluasi di luar periode.
- Uji `verifikasi_transkrip` untuk memastikan apakah operasi ini menulis status dan siapa yang berwenang.

### T-07 — Presensi QR
- Catat format `token` QR dari satu sesi uji dengan operator; uji karakteristik: masa berlaku, sekali pakai, ikatan ke mata kuliah/pertemuan/sesi, apakah token statis/predictable.
- Uji replay token yang sama pada sesi berbeda/akun B (dengan akun uji); uji token palsu/ubah satu karakter.
- Kriteria aman: token sekali pakai, berumur pendek, ditolak untuk akun/matkul yang tidak berhak.

### T-08 — Heregistrasi API dan JWT (perlu perluasan scope ke `api.siap.undip.ac.id`)
- Decode JWT `API_ACCESS_TOKEN`; uji: tanda tangan diubah, `exp` kedaluwarsa, `sub`/`scope` diubah, `alg` lain → server harus menolak.
- Dengan sesi A, panggil `GET`/`DELETE` `pengajuan_cuti/{id}` memakai `id` milik akun uji B; cek otorisasi.
- Uji CORS: `Origin` asing, `Origin: null`, preflight `OPTIONS`; pastikan tidak ada `Access-Control-Allow-Origin: *` dengan kredensial.
- Periksa apakah `submit` menerima parameter tambahan di luar form (mis. status, id) dan bagaimana server memvalidasinya.

### T-09 — Ekspor, cache, dan kebocoran informasi
- Panggil `report_pdf`, `kartu_transkrip/{lengkap,terbaik,inggris}`, `/penjadwalan/dosen?output=print|xlsx`, `getDataPt` dengan sesi A; periksa otorisasi dan header cache (`Cache-Control`, `Pragma`, `Expires`).
- Periksa apakah parameter tambahan seperti `nim`, `id`, `ta`, `smt` diterima pada endpoint ekspor; uji dengan identifier akun uji B.
- Periksa `localStorage` setelah logout dan `API_ACCESS_TOKEN` setelah logout.

### T-10 — Logging dan deteksi
- Konfirmasi apakah kegagalan otorisasi/CSRF dicatat dan apakah perubahan `flag_validasi`, `proses_irs/unirs`, `hapusDokumen`, `simpan-kuisioner`, presensi QR menghasilkan audit log dengan aktor, objek, waktu, dan nilai sebelum-sesudah.

---

## 9. Rekomendasi Perbaikan

### 9.1 Otorisasi (prioritas tertinggi)

1. **Ikat semua operasi ke subjek sesi, bukan parameter.** Endpoint yang menerima `nim` (`get_verifikasi_transkrip`, `verifikasi_transkrip`, `get-kuisioner`) harus mengambil NIM dari sesi dan menolak/mengabaikan `nim` klien; bila perlu parameter NIM untuk peran operator, terapkan pemeriksaan peran eksplisit.
2. **Periksa kepemilikan setiap identifier objek** (`id` nilai, `id_dokumen`, `id_mata_kuliah_semester`, `id_trx_mata_kuliah_semester`, `id_dosen`, `id_mks`, `id` pengajuan/cuti, `id` absensi) sebelum baca/tulis. Gunakan pemeriksaan kepemilikan terpusat, bukan pengecekan per halaman.
3. **Batasi `ajax_update_flag_validasi` dan `verifikasi_transkrip`** ke peran berwenang. Bila mahasiswa hanya perlu melihat status validasi, sediakan endpoint baca terpisah dan hapus handler tulis dari halaman mahasiswa.
4. **Uji regresi otorisasi** untuk seluruh endpoint di §4 dan §6.1 secara otomatis (A vs B, tanpa sesi, peran salah), termasuk kasus `get_irs` warisan.

### 9.2 CSRF, sesi, dan header

5. Pasang **token CSRF per aksi** (synchronizer atau double-submit dengan cookie terikat) pada seluruh endpoint tulis berbasis cookie, atau minimal validasi `Origin`/`Referer` yang ketat + `SameSite`; jangan mengandalkan default browser.
6. Set cookie sesi SIAP dengan `Secure; HttpOnly; SameSite=Lax` (atau `Strict` bila alur memungkinkan), pertimbangkan prefiks `__Host-`; tinjau masa hidup `cookiesession1`.
7. Tambahkan **CSP** dengan nonce/hash untuk inline script, **SRI** untuk skrip eksternal (bila dipertahankan), dan **Permissions-Policy**. CSP juga mengurangi dampak XSS terhadap token di HTML/localStorage.
8. Tambahkan `Cache-Control: no-store` pada respons yang memuat nilai/transkrip/IRS/dokumen dan pada ekspor PDF/XLSX yang dipersonalisasi.

### 9.3 Aturan bisnis dan integritas akademik

9. Tegakkan di server: paket mata kuliah prodi, prasyarat, batas SKS, bentrok jadwal, duplikasi, status kelulusan mata kuliah, periode pembukaan/pembatalan IRS, status cuti/heregistrasi, dan status validasi.
10. Buat endpoint `proses_irs`/`proses_unirs` idempoten, catat nilai sebelum-sesudah, dan tolak permintaan yang tidak valid dengan pesan umum (tanpa membocorkan data).
11. Validasi kuisioner evaluasi: keterikatan pada mata kuliah/dosen yang benar-benar diambil, periode evaluasi, satu kali isi (atau revisi yang terkontrol), validasi skema `data_jawaban`, dan batas ukuran.
12. Presensi QR: token acak berumur pendek, sekali pakai, terikat pada pertemuan/matkul, dan diverifikasi terhadap sesi/akun yang memindai; tolak replay.

### 9.4 Penanganan data dan privasi

13. Hapus/kurangi pengiriman `user: <NIM>` dan URL halaman ke `app-log.onwork.dev`; bila telemetri tetap diperlukan, minimalkan/anonimkan dan buat perjanjian pemrosesan data. Tinjau `hub.undip.cc` dan aset pihak ketiga lain yang dimuat di halaman akademis.
14. Minimalkan data di `localStorage`; hapus saat logout; jangan menyimpan data nilai/transkrip yang tidak perlu. Pertimbangkan token API jangka pendek yang dipertukarkan server-side alih-alih JWT di HTML.
15. Perketat CORS `api.siap.undip.ac.id` (allowlist origin SIAP, tanpa wildcard, kredensial terbatas), dan verifikasi penuh klaim JWT (`alg`, `kid`, `iss`, `aud`, `exp`, `sub`, `scope`) di setiap request.
16. Batasi akses ke `getDataPt`/ekspor jadwal dosen sesuai kebutuhan; rate limit endpoint pencarian/enumerasi.

### 9.5 Logging, audit, dan pengujian

17. Catat audit log untuk semua perubahan akademis (IRS, validasi, nilai, transkrip, dokumen, kuisioner, presensi, cuti/heregistrasi) dengan aktor, objek, waktu, IP, nilai lama/baru; kirim alarm untuk perubahan `flag_validasi`, akses transkrip lintas akun (403 berulang), dan lonjakan permintaan.
18. Tambahkan uji otorisasi otomatis ke CI/CD; jalankan uji ulang T-01–T-10 pada fase aktif dengan akun uji.
19. Evaluasi ulang temuan laporan Agustus 2026 (`get_irs` IDOR) dan pastikan perbaikannya terverifikasi, bukan diasumsikan dari perubahan JavaScript.
20. Rapikan sisa-sisa: endpoint komentar `include_makul_list`, perbedaan metode `kartu_transkrip_ajax`, judul `ADMIN`, URL `//` ganda.

---

## 10. Kesimpulan

Bagian akademis SIAP dan IRS menampilkan permukaan serangan yang lebar dan kaya identifier klien: hampir semua objek akademis (nilai, transkrip, dokumen, IRS, kuisioner, presensi) dirujuk oleh `id`/`nim` yang dikirim dari browser, sementara operasi tulis tersedia melalui handler AJAX yang, dari halaman yang diamati, tidak menampilkan token CSRF. Ini menjadikan **kontrol otorisasi per objek dan penegakan aturan bisnis di server** sebagai prioritas utama pengujian lanjutan.

Pada saat yang sama, tidak ada bukti dari observasi read-only ini bahwa kontrol tersebut gagal. Seluruh kandidat di §7 harus diperlakukan sebagai hipotesis pengujian. Langkah berikutnya yang paling bernilai adalah menjalankan T-01–T-06 dengan akun uji kedua dan persetujuan koordinasi prodi, lalu menutup celah yang terkonfirmasi dengan rekomendasi §9.

---

## 11. Lampiran — Pemetaan Bukti per Area

| Area | Bukti utama (nama sumber di artefak) |
|---|---|
| Inventaris halaman | `siap_walkthrough.md` (di dalam `agents.db`), `pages_summary.json`, `pages/01..14.json` (di dalam sandbox `/workspace/obs`) |
| Endpoint awal | `endpoints.json` (57 entri, dari walkthrough + inline JS) |
| Endpoint delta & parameter | `js_endpoints_extra.json` (47 entri), `js_analysis.md` |
| IRS inline JS | `04_irs.inline.js` (70.209 byte; handler `proses_irs`, `get_irs`, `get_khs`, `get_total_sks`, `ajax_update_flag_validasi`, verifikasi transkrip, dsb.) |
| Evaluasi | `07_evaluasi.inline.js` (`get-kuisioner`, `simpan-kuisioner`) |
| Jadwal | `11_jadwal_kuliah.inline.js`, `12_jadwal_dosen.inline.js` |
| Dokumen | `13_dokumen.inline.js` |
| SKPI | `08_skpi.inline.js` |
| Heregistrasi & API | `03_herreg.html` baris 1592, `05_keuangan.html` baris 1485 (`API_ACCESS_TOKEN`), inline JS `03_herreg.inline.js` |
| Catatan analis JS | `.state/notes.json` (7b381e) |
| Coverage | `coverage.json` entri 7, 8, 10, 11, 12 |

> **Peringatan penanganan artefak:** berkas `.state/agents.db`, `.state/notes.json`, `run.json`, dan `REPORT.md` memuat kredensial/PII mentah. Jangan dibagikan tanpa redaksi. Laporan ini dan `lampiran_endpoint_akademis_irs.csv` disusun tanpa memuat kredensial atau PII.

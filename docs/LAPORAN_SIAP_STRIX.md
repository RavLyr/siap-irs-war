# Laporan Ringkas — Pengujian Keamanan SSO & SIAP UNDIP dengan Strix

**Tanggal eksekusi:** 23 Desember 2026, 17:08–17:45 WIB (10:08–10:45 UTC)
**Run ID:** `sso-undip-ac-id_d079`
**Alat:** Strix 1.7.0 (headless, scan mode `standard`, max 80 turn)
**Model LLM:** `ocz/opencode-go/deepseek-v4.1-flash` via 9router lokal
**Target:** `https://sso.undip.ac.id` (alur login) dan `https://siap.undip.ac.id` (portal mahasiswa SIAP)
**Sifat pengujian:** observasi read-only — tanpa eksploitasi, tanpa payload, tanpa perubahan data
**Dasar:** Surat Perintah Ethical Pentest SSO No. 2587/UN7.F3.1/AK/XI/2026 (27 November 2026)
**Akun uji:** `<email akun uji>` (milik penguji)

---

## Ringkasan Temuan

| # | Severity | Temuan | Status |
|---|----------|--------|--------|
| 1 | **MEDIUM** (CVSS 5.3, CWE-540) | Password SSO mahasiswa tertanam di inline JavaScript dashboard SSO yang terautentikasi, dan ikut masuk ke query string URL `proxy.undip.ac.id` | Filed — observasi statis, tidak divalidasi aktif |
| 2 | LOW–MEDIUM | `composer.json` dan `composer.lock` dapat diakses publik di kedua host | Observasi |
| 3 | LOW | Cookie sesi SIAP tanpa `Secure`/`SameSite`; tidak ada `Content-Security-Policy`/`Permissions-Policy` di kedua host | Observasi |
| 4 | INFO | Bearer JWT API (EdDSA, 1 jam) tertanam di HTML SIAP; telemetri NIM ke `app-log.onwork.dev`; handoff SSO→SIAP `?t=btoa(time)`; data NIM di `localStorage`; sisa artefak demo & Google API key; soft-404 di SSO | Observasi |

**Skor keseluruhan Strix:** Moderate — 1 temuan MEDIUM, 3 observasi LOW, 4 observasi informasional.
Tidak ada eksploitasi aktif yang dilakukan; temuan MEDIUM belum merupakan rantai serangan penuh karena belum ditemukan vektor XSS/script-injection untuk membaca halaman.

---

## Detail Temuan Utama (MEDIUM)

**Judul:** Student SSO password embedded in obfuscated client-side JavaScript on authenticated SSO dashboard
**Lokasi:** `GET https://sso.undip.ac.id/pages/dashboard` (hanya dikembalikan ke sesi yang sudah login; tanpa login → 307 ke `/auth/user/login`)

**Ringkasan:**
- Halaman dashboard memuat tile layanan perpustakaan (ScienceDirect, Scopus, Worldcat, dll.) dengan `onclick="return open_proxy();"`.
- Di dalam halaman ada array inline `_$_ade5` berisi URL yang di-hex-escape (`\x68\x74...`).
- Setelah hex di-decode: `https://proxy.undip.ac.id/login?m=sso&...=<blob>`.
- Blob di-decode berlapis (6× base64) menghasilkan `<email akun uji>~*#*~<base64 password>`, lalu decode terakhir menghasilkan password 11 karakter — **sama persis dengan password akun Microsoft/SSO yang dipakai login** pada pengujian ini. (Nilai password tidak ditulis di laporan ini.)
- Kode `open_proxy()` membuka URL tersebut di window baru, sehingga nilai kredensial juga dikirim ke host lain (`proxy.undip.ac.id`) lewat query string.

**Mengapa penting:**
- Kredensial berada di body halaman (bukan cookie HttpOnly). Siapa pun yang bisa membaca DOM halaman — mis. lewat XSS, ekstensi browser, atau akses lokal ke browser — dapat mengambil password akun.
- Kredensial di query string berisiko tercatat di access log, browser history, dan referrer.
- Obfuscation (hex + base64 berlapis) bukan kontrol keamanan.

**Belum terbukti:** belum ada XSS/vektor pembaca halaman yang ditemukan di `sso.undip.ac.id`; belum dicek apakah pola ini juga berlaku untuk akun mahasiswa lain.

**Rekomendasi segera:** hapus password dari HTML/JS/URL dashboard; ganti dengan token exchange server-side (short-lived, single-use, mis. OIDC/SAML); rotasi password akun terdampak; audit access log `proxy.undip.ac.id`; tambahkan CSP yang ketat.

---

## Observasi Lain

- **Manifest dependensi publik:** `https://siap.undip.ac.id/composer.json` + `composer.lock` (107 paket, CodeIgniter) dan `https://sso.undip.ac.id/composer.json` + `composer.lock` (52 paket) → 200 OK. Tidak ditemukan secret/APP_KEY di dalamnya.
- **Cookie & header:** `sia_app_session` (2 jam) dan `cookiesession1` (~1 tahun) HttpOnly tapi tanpa `Secure`/`SameSite`; cookie SSO sudah `HttpOnly; Secure; SameSite=Lax`. Ada HSTS, X-Frame-Options SAMEORIGIN, X-Content-Type-Options nosniff, Referrer-Policy; belum ada CSP dan Permissions-Policy. TLS valid (Sectigo OV wildcard `*.undip.ac.id`).
- **JWT API di HTML:** halaman SIAP (`/herreg/mhs/home`, `/keuangan/mhs/keuangan`) memuat `API_ACCESS_TOKEN` EdDSA (`kid: siap.eddsa`, `scope: ["student"]`, expired 1 jam) yang dikirim sebagai `Authorization: Bearer` ke `api.siap.undip.ac.id`.
- **Telemetri pihak ketiga:** halaman SIAP mengirim data `{domain, uri, user:<NIM>, user_group:"mhs", ...}` ke `https://app-log.onwork.dev/push` dan memuat `app-log.onwork.dev/hub.js`.
- **Handoff SSO→SIAP:** parameter `?t=` dihitung di sisi klien sebagai `btoa(unix timestamp)`.
- **Lain-lain:** data berkunci NIM di `localStorage`; script anti-devtools terobfuscasi; Google Calendar API key (tema demo) di `fullcalendar.js`; komentar endpoint `/sso/login` & `/sso/authen`; tidak ada SRI pada script eksternal; halaman `/mhs/` berjudul "ADMIN"; soft-404 (HTTP 200) di SSO; tidak ada `.git` exposure; tidak ada stack trace verbose.
- **Hal positif:** login SSO memakai `csrf_sso` + `csrf_cookie_sso`; logout membatalkan sesi SIAP; tidak ada gate otorisasi di sisi klien; halaman terautentikasi hanya menampilkan data akun yang sedang login.

---

## Cakupan Aktivitas

- Login: SSO → Microsoft Entra ID (satu percobaan password, tanpa OTP) → dashboard SSO → handoff ke SIAP → `/pages/mhs/dashboard`.
- 15 halaman/tab SIAP yang terautentikasi dikunjungi: dashboard, profile, notifications, heregistrasi, IRS/KHS/transkrip, keuangan, absensi scanner, evaluasi PBM, SKPI, KKN, kalender akademik, jadwal kuliah, jadwal dosen, dokumen mahasiswa, dashboard SSO.
- 73 file JavaScript same-host dianalisis; 104 observasi endpoint/parameter (57 dari UI/JS + 47 dari analisis JS) — kandidat endpoint state-changing hanya dicatat, tidak dipanggil.
- Tidak ada scanner (nmap/sqlmap/ffuf/nuclei/nikto/hydra), tidak ada payload, tidak ada brute force, tidak ada perubahan data, tidak ada akses data akun lain, tidak ada host lain yang diprobe.

---

## Rekomendasi / Tindak Lanjut

**Segera (minggu ini):**
1. Hapus password dari dashboard SSO / `open_proxy()`; ganti dengan token exchange server-side.
2. Rotasi password akun terdampak; cek access log `proxy.undip.ac.id`.
3. Tambahkan CSP dan Permissions-Policy di kedua host.

**Jangka pendek (1–2 minggu):**
4. Blokir `composer.json`/`composer.lock` dari web root; review versi dependensi.
5. Set `Secure` + `SameSite` pada cookie SIAP; review lifetime `cookiesession1`; perbaiki soft-404 SSO.
6. Review desain bearer JWT di HTML; review telemetri `app-log.onwork.dev`; bersihkan artefak demo & rotasi Google API key.

**Fase active validation berikutnya (perlu otorisasi terpisah):**
7. Uji IDOR/BOLA pada parameter `nim`, `id`, `id_dokumen`, `id_mata_kuliah_semester`, `id_dosen`, `pengajuan`, `token` dll.
8. Uji CSRF dan otorisasi server-side pada endpoint state-changing (`proses_irs`, `proses_unirs`, `ajax_update_flag_validasi`, `hapusDokumen`, `simpan-kuisioner`, `v2/heregistrasi/*`, dll.).
9. Uji replay/forgery token handoff `?t=btoa(time)`, parameter OAuth, CSRF form login lokal SIAP, validasi tanda tangan/klaim `API_ACCESS_TOKEN`, XSS di halaman SSO/SIAP.
10. Konfirmasi apakah pola password tertanam berlaku untuk semua akun mahasiswa.

---

## Artefak

- `strix_runs/sso-undip-ac-id_d079/penetration_test_report.md` — laporan lengkap Strix (English)
- `strix_runs/sso-undip-ac-id_d079/vulnerabilities/vuln-0001.md` — detail temuan MEDIUM + langkah decode (password diredaksi)
- `strix_runs/sso-undip-ac-id_d079/run.json`, `findings.sarif`, `vulnerabilities.csv`, `coverage.json` — metadata & artefak run
- `strix view sso-undip-ac-id_d079` — viewer lokal

**Catatan keamanan:** `run.json`, `.state/notes.json`, `strix-siap-instruction.md`, dan sebagian artefak state memuat kredensial apa adanya karena dipakai saat run. Jangan dibagikan mentah-mentah; bagikan `penetration_test_report.md` / `vuln-0001.md` (keduanya tidak memuat password) atau file ringkasan ini.

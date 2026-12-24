# SIAP UNDIP: War IRS dan Analisis Akademis

Alat untuk mendaftarkan kelas IRS di SIAP UNDIP (`https://siap.undip.ac.id`) dari terminal dengan cookie sesi akun sendiri. Isinya runner batch headless, TUI curses, launcher login SSO, dan skrip Playwright untuk mengambil cookie sesi. Repositori ini juga menyimpan laporan analisis read-only area akademis dan IRS dari pengujian Desember 2026.

Semua request menuju endpoint yang sama dengan yang dipanggil UI SIAP:

| Fungsi | Method | Path |
|---|---|---|
| Halaman IRS, sumber notice periode | GET | `/irs/mhs/irs` |
| Katalog MK dan status tiap blok | POST | `/irs/mhs/irs/ajax_irs_data/list` |
| Kartu jadwal, ruang, dosen, dan kuota per kelas | POST | `/irs/mhs/irs/ajax_irs_data/table` |
| MK yang sudah diambil dan total SKS | GET | `/irs/mhs/irs/ajax_irs_diambil` |
| Pengambilan satu kelas | POST | `/irs/mhs/irs/proses_irs` |

`proses_irs` menerima satu parameter, `id_mata_kuliah_semester`, yaitu ID satu kelas. Halaman IRS mahasiswa tidak memakai CSRF token; autentikasi cukup dari cookie sesi `sia_app_session` dan `cookiesession1`.

Tiga perilaku yang membedakan alat ini dari klik manual di web:

- Submit langsung satu `POST proses_irs` per kelas, tanpa modal, `setTimeout(500ms)`, dan reload tabel jadwal 650 KB setiap kali klik.
- Mode `--wait` hemat saat periode IRS tutup. Selama notice periode masih ada, runner hanya mengambil halaman `/irs` tiap `--gate-poll` detik, lalu fetch penuh dan submit begitu notice hilang.
- Kelas yang ditolak (`status=0`) dibuang dari daftar kandidat target itu, kelas lain dicoba sampai `--attempts` habis, lalu hasilnya diverifikasi lewat `/ajax_irs_diambil`.

## Isi repositori

| Berkas | Fungsi |
|---|---|
| `siap_batch.py` | Runner headless: tunggu katalog buka, pilih kelas, submit berurutan, verifikasi, retry. |
| `siap_irs_tui.py` | TUI curses: pilih kelas, filter, auto-refresh, plan spoiler, auto-submit, snapshot. |
| `siap_irs_war.py` | Library bersama (`SiapClient`, parser HTML, `Target`) sekaligus CLI awal dengan `--target`. |
| `siap_war.py` | Launcher login: tanya email dan password, jalankan `siap_cookie.js`, lalu exec TUI. |
| `siap_cookie.js` | Ambil cookie SIAP lewat Playwright: SSO, Microsoft OAuth, lalu redirect ke SIAP. |
| `irs_targets.example.json` | Contoh file plan. |
| `requirements.txt`, `package.json` | Dependensi Python dan Node. |
| `docs/` | Laporan analisis akademis/IRS, lampiran endpoint, ringkasan Strix. |

## Instalasi

Prasyarat: Python 3.10 atau lebih baru, Node.js 18 atau lebih baru, dan Chromium untuk Playwright. Diuji dengan Python 3.12, Node 22, `requests` 2.31, `beautifulsoup4` 4.15.

```bash
pip install -r requirements.txt

npm install
npx playwright install chromium
```

`siap_cookie.js` mencari Playwright dengan urutan: `require('playwright')` dari folder repo, env `PLAYWRIGHT_MODULE`, lalu `~/.config/opencode/mcp-servers/node_modules/playwright`. Browser dicari di cache Playwright; isi `CHROME_BIN` kalau ingin memakai Chromium lain.

## Autentikasi dan cookie

Semua skrip Python menerima cookie dengan salah satu dari tiga cara:

```bash
export SIAP_COOKIE='sia_app_session=...; cookiesession1=...'
python3 siap_batch.py --cookie "$SIAP_COOKIE" ...
python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt ...
python3 siap_batch.py --cookies-json state_siap.json ...
```

Keterangan:

- `--cookies-file` membaca format `nama=nilai` per baris. File yang ditulis `siap_cookie.js` berisi satu baris `sia_app_session=...; cookiesession1=...`.
- `--cookies-json` membaca storageState Playwright (`{"cookies": [...]}`), yaitu format file yang sama dengan `--out` milik `siap_cookie.js`.
- `--gate-poll` dan `--poll` mengatur ritme request, bukan autentikasi.

### Login otomatis lewat Playwright

```bash
SSO_EMAIL='email@students.undip.ac.id' SSO_PASSWORD='...' \
node siap_cookie.js \
  --out /tmp/opencode/siapcheck/state_siap.json \
  --cookie-file /tmp/opencode/siapcheck/cookie_line.txt
```

Alur di dalam `siap_cookie.js`:

1. Membuka `https://sso.undip.ac.id/` lalu mengisi form email SSO.
2. Melewati redirect Microsoft OAuth (`login.microsoftonline.com`), mendeteksi langkah password sebelum email karena halaman "Masukkan sandi" Microsoft tetap menampilkan input email.
3. Menunggu redirect balik ke dashboard SSO, membuka SIAP, lalu menyimpan cookie `sia_app_session` dan `cookiesession1`.
4. Kalau state lama di `--out` masih punya sesi SIAP valid, login penuh dilewati.

Opsi lain: `--headed` untuk menampilkan jendela Chromium, `--print-cookie` untuk mencetak baris cookie ke stdout. File `cookie_line.txt` ditulis dengan mode `0600`.

### Lewat launcher `siap_war.py`

```bash
python3 siap_war.py --plan irs_targets.json --auto-sec 3 --auto-submit
python3 siap_war.py --skip-login --plan irs_targets.json --auto-sec 3
python3 siap_war.py --email nama@students.undip.ac.id --headed --plan irs_targets.json
```

`siap_war.py` menanyakan email (kecuali `--email` diisi) dan password lewat `getpass` supaya tidak tampil di terminal, menjalankan `siap_cookie.js`, lalu exec `siap_irs_tui.py` sambil meneruskan `--watch`, `--targets`, `--plan`, `--auto-sec`, `--auto-submit`, `--delay`, dan `--snapshot`. Path default: state di `/tmp/opencode/siapcheck/state_siap.json`, cookie di `/tmp/opencode/siapcheck/cookie_line.txt`.

## Format file plan

```json
{
  "targets": [
    {
      "name": "Rekayasa Perangkat Lunak",
      "makul_id": "56598",
      "class": "A",
      "priority": 1
    },
    {
      "name": "Praktikum Sistem Basis Data",
      "makul_id": "56602",
      "class": "A",
      "priority": 2,
      "allow_other_class": false
    }
  ]
}
```

| Field | Wajib | Isi |
|---|---|---|
| `makul_id` | salah satu dari `makul_id`, `code`, `name`, `id_mk_smt` | ID MK kurikulum (`id_trx_mata_kuliah_kurikulum`). Dipakai untuk meminta kelas MK itu di `/list` dan `/table` lewat `requested_makul[...]`/`include_makul[...]`. |
| `id_mk_smt` | | ID satu penawaran kelas (`id_mata_kuliah_semester`), nilai yang dikirim ke `proses_irs`. Berubah tiap periode, jadi jangan menyalin ID dari semester lama. |
| `code` | | Kode MK, contoh `TSK1624302`. |
| `name` | | Potongan nama MK; pencocokan substring tanpa membedakan huruf besar-kecil. |
| `class` atau `kelas` | opsional | Preferensi huruf kelas. Kelas yang cocok didahulukan; bila tidak ada, kelas lain dipakai selama `allow_other_class` bernilai true. |
| `allow_other_class` | opsional | Default `true`. Isi `false` kalau hanya kelas di `class` yang boleh diambil. |
| `priority` | opsional | Urutan submit, angka kecil lebih dulu. Default `50 + urutan` di file. |
| `lecturers` atau `dosen` | opsional | Daftar kata kunci dosen. Hanya dipakai `siap_irs_war.py`; TUI dan `siap_batch.py` menampilkan dosen di detail kelas tanpa memakainya untuk memilih. |

File plan juga boleh berupa array string dengan format `ID_ATAU_KODE[:KELAS[:PRIORITY]]`, contoh `"56590:B:1"`.

Kunci top-level lain di `irs_targets.example.json` (`prefer_free_quota`, `poll_seconds`, `max_wait_seconds`, `attack_timeout_seconds`, `attempts_per_target`, `retry_delay`, `delay_between_courses`) hanya dibaca `siap_irs_war.py`. `siap_batch.py` dan `siap_irs_tui.py` hanya membaca `targets`; pengaturan waktu dan retry diatur lewat flag CLI.

Tiga identitas yang sering tertukar:

| Nama | Artinya | Dipakai untuk |
|---|---|---|
| `makul_id` | ID mata kuliah di kurikulum | Menarik data kelas satu MK dari `/list` dan `/table` |
| `id_mk_smt` | ID satu kelas/penawaran (`id_mata_kuliah_semester`) | Body `POST proses_irs` |
| `code` | Kode mata kuliah, mis. `TSK1624302` | Pencocokan target di file plan |

## Runner batch headless (`siap_batch.py`)

```bash
# 1. Lihat kandidat tanpa submit
python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \
  --plan irs_targets.json --dry-run

# 2. Eksekusi sekali jalan (katalog sudah siap, periode sudah buka)
python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \
  --plan irs_targets.json --execute

# 3. Mode war: tunggu periode buka dan kelas muncul, submit, verifikasi
python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \
  --plan irs_targets.json --execute --wait \
  --poll 2 --gate-poll 5 --max-wait 28800 --delay 0.5 --attempts 12

# 4. Tanpa plan: semua kelas yang tersedia, satu kelas terbaik per MK
python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \
  --all-available --dry-run
```

Ringkasan perilaku:

- `--dry-run` mencetak status tiap target (`SIAP ...`, `SUDAH TERPILIH ...`, `MENUNGGU ...`) beserta maksimal tiga kelas alternatif. `--dump-json FILE` menyimpan hasil pilihan ke JSON. `--dry-run` dan `--execute` tidak boleh dipakai bersamaan.
- Tanpa `--wait`, runner fetch, submit target yang siap, verifikasi, lalu fetch sekali lagi untuk memastikan status. Kalau masih ada target belum selesai atau belum ada kandidat siap, exit code 2.
- Dengan `--wait`, runner mengulang sampai semua target plan selesai, tidak ada kartu `add` tersisa di mode `--all-available`, atau `--max-wait` habis.
- `--all-available` membentuk target dari setiap MK yang punya kartu `add`. Pada `--dry-run` ditampilkan satu kandidat terbaik per MK beserta alternatifnya; saat `--execute`, runner mengulang sampai tidak ada kartu `add` tersisa atau `--max-wait` habis.
- Kandidat diurutkan: kelas dengan sisa kuota lebih dari 0 didahulukan, lalu sisa kuota terbesar, lalu huruf kelas. Pada mode plan, kelas sesuai `class` ditempatkan di depan dan kelas lain menjadi cadangan selama `allow_other_class` true.
- Submit berurutan sesuai prioritas, satu POST per kelas. `status=1` dihitung berhasil; `status=0` membuat kelas itu diblokir untuk target terkait dan kandidat lain dicoba pada putaran berikutnya. Setelah semua kandidat habis, daftar boleh diulang selama jumlah percobaan target belum mencapai `--attempts` (default 8).
- Setelah submit, runner memanggil `/ajax_irs_diambil`. Kelas yang sudah muncul sebagai `DIPILIH` dianggap selesai walaupun POST sebelumnya timeout. Menjalankan ulang runner aman karena target yang sudah terpilih tidak di-submit lagi.
- `--wait-all` menunda semua submit selama masih ada target plan yang kelasnya belum muncul di katalog (`MENUNGGU`), lalu mengirim semuanya dalam satu putaran.

### Beban request saat `--wait`

| Kondisi | Request per siklus | Keterangan |
|---|---|---|
| Periode TUTUP | 1 GET halaman `/irs` | Sekitar 250 KB, interval `--gate-poll` (default 5 detik) plus jitter |
| Periode BUKA | 4 request | Halaman, `/list`, `/table` (sekitar 650 KB), `/diambil`; interval `--poll` (default 2 detik) |
| Submit | 1 POST kecil per kelas | Jeda `--delay` (default 0) |

Kegagalan fetch pada mode `--wait` di-retry dengan backoff eksponensial (kelipatan dua, maksimal 60 detik) ditambah jitter 0,85 sampai 1,15 kali.

### Exit code

| Kode | Arti |
|---|---|
| `0` | Selesai: semua target plan terpilih, atau mode `--all-available` tidak menyisakan kelas `add`. |
| `1` | Error argumen/fetch, fetch gagal pada mode tanpa `--wait`, atau semua kandidat gagal setelah `--attempts` habis. |
| `2` | Timeout `--max-wait` (periode belum buka atau kelas target belum muncul), atau tidak ada kandidat siap pada fetch tunggal. |
| `3` | Sesi habis: redirect ke SSO/login atau HTTP 401, 403, 419. Segarkan cookie lalu jalankan ulang. |
| `130` | Dihentikan manual dengan Ctrl-C. |

### Kemungkinan gagal dan penanganannya

| Kejadian | Tanda di log | Penanganan |
|---|---|---|
| Server 502/503/timeout | `fetch error (Nx): ... retry Xs` | Backoff eksponensial plus jitter; tetap berjalan selama `--wait`. |
| Server mati total | Request menggantung sampai timeout 25 sampai 40 detik | Retry terus; submit baru jalan setelah backend merespons. |
| Sesi habis | `SESI HABIS: ...`, exit code 3 | Segarkan cookie, jalankan perintah yang sama. Target yang sudah terpilih tidak diulang. |
| Notice periode berubah | Mode hemat tidak pernah keluar dari status TUTUP | Jalankan dengan `--no-period-gate`; fetch penuh tetap dilakukan dan server yang menolak kalau periode memang belum buka. Asumsi ini perlu dicek saat periode pengisian pertama kali dibuka. |
| Kelas ditolak | `DITOLAK (status=0): ...` | Kelas dibuang dari kandidat target itu, kandidat lain dicoba sampai `--attempts`. |
| Semua kandidat ditolak (kuota habis, bentrok, limit SKS, duplikat) | `DITOLAK (status=0)` berulang | Target itu gagal; target lain tetap diproses. Hasil akhir bisa sebagian. |
| POST timeout padahal tersimpan | `ERROR: request gagal ... proses_irs` | Fetch berikutnya melihat kelas sudah `DIPILIH`, target ditandai selesai. Cek `verifikasi: total_sks=...`. |
| `status=1` tetapi SKS tidak bertambah | `OK` tanpa perubahan total SKS | Belum ada assertion otomatis; cek `--dry-run` setelah selesai. |
| Target tidak muncul | `MENUNGGU ...` sampai timeout | Cek penulisan `makul_id`/`code`/`name` dan pastikan katalog semester sudah tayang; jangan pakai `id_mk_smt` dari semester lama. |
| HTTP 403 dari WAF | `SESI HABIS` atau `fetch error` | Bisa salah deteksi sesi habis; segarkan cookie lalu coba lagi. |

## TUI (`siap_irs_tui.py`)

```bash
python3 siap_irs_tui.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \
  --plan irs_targets.json --auto-sec 3 --auto-submit

python3 siap_irs_tui.py --cookies-json state_siap.json --watch 56598,56602 --auto-sec 3

python3 siap_irs_tui.py --cookies-json state_siap.json --snapshot
```

Tiga tab: **Kelas** (semua MK terjadwal beserta kelas tersedia/terpilih), **Belum terjadwal** (MK wajib yang belum punya kartu), dan **IRS dipilih** (hasil `/ajax_irs_diambil`). `--watch` menambahkan `makul_id` ke parameter `requested_makul`/`include_makul` pada `/list` dan `/table`; `--targets` hanya mengambil `makul_id` dari file target untuk keperluan watch yang sama.

| Tombol | Aksi |
|---|---|
| `↑`/`k`, `↓`/`j` | Pindah baris |
| `PgUp`, `PgDn` | Lompat 10 baris |
| `g`, `G` | Awal atau akhir daftar |
| `1`, `2`, `3` atau `Tab` | Pindah tab Kelas, Belum terjadwal, IRS dipilih |
| `Spasi` | Tandai atau batalkan kelas di tab Kelas |
| `a` | Auto-pick satu kelas per MK: sisa kuota terbesar, kelas berhuruf lebih awal bila sisa sama |
| `u` | Hapus semua tanda |
| `p` | Aktifkan ulang mode plan dan terapkan lagi penandaan otomatisnya |
| `Enter` | Submit kelas yang ditandai (dengan dialog konfirmasi) |
| `/` | Filter baris |
| `c` | Hapus filter |
| `r` | Refresh katalog dan IRS diambil |
| `q` | Keluar |

`--plan FILE` menandai otomatis kelas terbaik yang tersedia untuk setiap target. Aksi manual (`Spasi`, `a`, `u`) mematikan penandaan otomatis dan menampilkan `(manual)` di status bar; tekan `p` untuk mengembalikannya. Dengan `--auto-submit`, TUI mengirim semua target plan begitu semuanya tertandai. Submit mengirim satu POST per kelas dengan jeda `--delay`, lalu memverifikasi lewat `/ajax_irs_diambil`. `--auto-sec N` me-refresh katalog tiap N detik. `--snapshot` mencetak dump state tanpa membuka TUI.

## CLI awal (`siap_irs_war.py`)

```bash
python3 siap_irs_war.py --targets irs_targets.json --dry-run
python3 siap_irs_war.py --target 'TSK1624302:D' --dry-run
python3 siap_irs_war.py --targets irs_targets.json --execute --wait-open
```

`--target` menerima format `KODE[:KELAS[:PRIORITY]]`, `MAKUL_ID[:KELAS]`, atau `NAMA[:KELAS]`. Mode `--wait-open` menunggu target muncul dan periode dibuka; `--no-period-gate` melewati pengecekan teks notice periode. Modul ini juga menjadi sumber `SiapClient`, parser HTML (`parse_table_cards`, `parse_list_blocks`, `parse_diambil`), dan `Target` yang dipakai skrip lain.

## Status verifikasi

Per 23 Desember 2026, verifikasi live ke `siap.undip.ac.id` seluruhnya read-only dengan akun uji sendiri:

- Login SSO lewat Microsoft OAuth sampai mendapat cookie SIAP berhasil. Login penuh butuh sekitar 26 detik; pemakaian ulang state yang masih valid jauh lebih cepat.
- `/list`, `/table`, `/ajax_irs_diambil`, `get_irs`, `get_total_sks`, dan `get_khs` dipanggil GET/POST read-only. `/table` mengembalikan 17 kartu aktif (`data-id-mk-smt`) dan 40 kartu non-klik yang tetap menyimpan data kelas di `data-content`.
- Saat itu periode IRS sedang tutup: halaman menampilkan "Tidak dalam periode pembatalan IRS" (1 sampai 15 September 2026), katalog Genap 2026/2027 masih kosong, dan kalender akademik live baru memuat Gasal 2026/2027.

`POST /irs/mhs/irs/proses_irs` belum pernah dipanggil ke server live. Jalur submit, retry kandidat, auto-submit TUI, dan verifikasi baru diuji dengan mock dan unit test. Begitu periode pengisian dibuka, segarkan cookie, cek kandidat dengan `--dry-run`, lalu jalankan mode `--execute --wait`.

## Laporan

- `docs/LAPORAN_SIAP_AKADEMIS_IRS.md`: analisis lanjutan area akademis dan IRS, mencakup 12 area halaman, inventaris endpoint, dan kandidat risiko dengan prioritas validasi P1 sampai P3.
- `docs/lampiran_endpoint_akademis_irs.csv`: matriks 43 endpoint akademis dan IRS, 10 di antaranya state-changing.
- `docs/LAPORAN_SIAP_STRIX.md`: ringkasan pengujian Strix 1.7.0 (1 temuan MEDIUM CWE-540, 3 observasi LOW, 4 INFO) dengan email akun uji disamarkan.

Artefak mentah seperti `recon/`, `strix_runs/`, `.playwright-mcp/`, `strix-config.json`, log, dan file berisi kredensial atau data pribadi tidak di-commit dan sudah masuk `.gitignore`.

## Catatan pemakaian

- Alat ini untuk akun milik sendiri. Endpoint yang dipanggil sama dengan endpoint UI mahasiswa yang sedang login.
- `state_siap.json` dan `cookie_line.txt` setara kredensial sesi. Jangan di-commit atau dibagikan.
- Saat server sedang berat, biarkan `--gate-poll` di 5 detik atau lebih dan `--poll` di 2 detik atau lebih. Satu siklus fetch penuh memindahkan sekitar 900 KB.

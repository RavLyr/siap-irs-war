#!/usr/bin/env python3
# siap_irs_war.py — otomasi "war IRS" SIAP UNDIP untuk akun sendiri.
# Alur: polling kesiapan katalog -> parse kartu kelas dari /ajax_irs_data/table
# -> pilih kelas sesuai prioritas -> POST /irs/mhs/irs/proses_irs -> verifikasi.
#
# Dependensi: python3, requests, beautifulsoup4
#   pip install requests beautifulsoup4
#
# Autentikasi (pilih salah satu):
#   export SIAP_COOKIE='sia_app_session=...; cookiesession1=...'
#   python3 siap_irs_war.py --cookies-json state_siap.json ...
#   python3 siap_irs_war.py --cookies-file cookies.txt ...
#   python3 siap_irs_war.py --cookie 'sia_app_session=...; cookiesession1=...' ...
# Catatan: cookie diambil dari DevTools > Network > request siap.undip.ac.id
# (Cookie: sia_app_session dan cookiesession1, keduanya HttpOnly).

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

BASE = "https://siap.undip.ac.id"
IRS_PAGE = "/irs/mhs/irs"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class SiapError(RuntimeError):
    pass


class SessionExpired(SiapError):
    pass


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def strip_tags(value: str) -> str:
    if not value:
        return ""
    return BeautifulSoup(value, "html.parser").get_text(" ", strip=True)


def to_int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Cookie / session
# ---------------------------------------------------------------------------

def _parse_cookie_line(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split(";"):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()
        if name:
            out[name] = value
    return out


def load_cookies(args: argparse.Namespace) -> dict[str, str]:
    cookies: dict[str, str] = {}

    if args.cookie:
        cookies = _parse_cookie_line(args.cookie)
    elif os.environ.get("SIAP_COOKIE"):
        cookies = _parse_cookie_line(os.environ["SIAP_COOKIE"])
    elif args.cookies_file:
        raw_lines = Path(args.cookies_file).read_text(encoding="utf-8").splitlines()
        for line in raw_lines:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                cookies.update(_parse_cookie_line(line))
    elif args.cookies_json:
        state = json.loads(Path(args.cookies_json).read_text(encoding="utf-8"))
        for c in state.get("cookies", []):
            domain = str(c.get("domain", ""))
            name = str(c.get("name", ""))
            # Hanya cookie milik host SIAP; jangan bawa cookie disk/SSO ke SIAP.
            if domain == "siap.undip.ac.id" or domain.endswith(".siap.undip.ac.id"):
                if name:
                    cookies[name] = str(c.get("value", ""))

    if not cookies:
        raise SystemExit(
            "Cookie SIAP belum diberikan. Set SIAP_COOKIE, atau pakai "
            "--cookie / --cookies-file / --cookies-json."
        )
    if "sia_app_session" not in cookies:
        raise SystemExit("Cookie 'sia_app_session' tidak ditemukan.")
    return cookies


class SiapClient:
    def __init__(self, cookies: dict[str, str]):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": UA,
            "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
        })
        for name, value in cookies.items():
            self.s.cookies.set(name, value, domain="siap.undip.ac.id", path="/")

    def _request(self, method: str, path: str, *, ajax: bool = False,
                 data: dict[str, str] | None = None, timeout: float = 25.0) -> requests.Response:
        headers: dict[str, str] = {"Referer": BASE + IRS_PAGE}
        if ajax:
            headers["X-Requested-With"] = "XMLHttpRequest"
            if method == "POST":
                headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
        try:
            r = self.s.request(method, BASE + path, headers=headers, data=data, timeout=timeout)
        except requests.RequestException as exc:
            raise SiapError(f"request gagal: {method} {path}: {exc}") from exc

        parsed = urlparse(r.url)
        if "sso.undip.ac.id" in parsed.netloc or "/auth/user/login" in parsed.path:
            raise SessionExpired("sesi SIAP berakhir (diarahkan ke SSO/login).")
        if r.status_code in (401, 419):
            raise SessionExpired(f"HTTP {r.status_code} dari SIAP; cookie kemungkinan kedaluwarsa.")
        if r.status_code == 403:
            raise SessionExpired("HTTP 403 dari SIAP; cookie invalid/kedaluwarsa.")
        if r.status_code >= 400:
            snippet = re.sub(r"\s+", " ", r.text[:300])
            raise SiapError(f"HTTP {r.status_code} {method} {path}: {snippet}")
        return r

    def page_irs(self) -> str:
        return self._request("GET", IRS_PAGE, timeout=30.0).text

    def diambil(self) -> dict[str, Any]:
        r = self._request("GET", "/irs/mhs/irs/ajax_irs_diambil", ajax=True)
        return r.json()

    def list_catalog(self, requested_ids: Iterable[str] = (), include_ids: Iterable[str] = ()) -> dict[str, Any]:
        data: dict[str, str] = {}
        for mid in requested_ids:
            data[f"requested_makul[{mid}]"] = str(mid)
        for mid in include_ids:
            data[f"include_makul[{mid}]"] = str(mid)
        r = self._request("POST", "/irs/mhs/irs/ajax_irs_data/list", ajax=True, data=data)
        return r.json()

    def table(self, requested_ids: Iterable[str] = (), include_ids: Iterable[str] = ()) -> str:
        data: dict[str, str] = {}
        for mid in requested_ids:
            data[f"requested_makul[{mid}]"] = str(mid)
        for mid in include_ids:
            data[f"include_makul[{mid}]"] = str(mid)
        r = self._request("POST", "/irs/mhs/irs/ajax_irs_data/table", ajax=True, data=data, timeout=40.0)
        # Respons endpoint ini adalah JSON string yang berisi HTML tabel.
        try:
            value = r.json()
            return value if isinstance(value, str) else json.dumps(value)
        except ValueError:
            return r.text

    def makul_lain(self, q: str = "", page: int = 1) -> list[dict[str, Any]]:
        # Hanya q + page. Mengirim requested_makul/include_makul di sini
        # memicu HTTP 500 pada observasi 23 Des 2026.
        r = self._request(
            "POST", "/irs/mhs/irs/ajax_irs_data_makul_lain", ajax=True,
            data={"q": q, "page": str(page)},
        )
        value = r.json()
        return value if isinstance(value, list) else []

    def proses_irs(self, id_mk_smt: str) -> dict[str, Any]:
        r = self._request(
            "POST", "/irs/mhs/irs/proses_irs", ajax=True,
            data={"id_mata_kuliah_semester": str(id_mk_smt)},
        )
        try:
            value = r.json()
        except ValueError:
            raise SiapError(f"respons proses_irs bukan JSON: {r.text[:300]}")
        return value if isinstance(value, dict) else {"status": 0, "text": str(value)}


# ---------------------------------------------------------------------------
# Parser HTML
# ---------------------------------------------------------------------------

def parse_diambil(html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html or "", "html.parser")
    rows: list[dict[str, Any]] = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 7:
            continue
        code = tds[1].get_text(strip=True)
        if not re.fullmatch(r"[A-Z]{2,6}\d{6,}", code):
            continue
        btn = tr.select_one("button[data-id-mk-smt]")
        rows.append({
            "code": code,
            "name": strip_tags(str(tds[2])),
            "class": tds[4].get_text(strip=True),
            "smt": tds[3].get_text(strip=True),
            "sks": tds[6].get_text(strip=True) if len(tds) > 6 else "",
            "id_mk_smt": btn.get("data-id-mk-smt", "") if btn else "",
        })
    return rows


def parse_list_blocks(catalog: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Peta makul_id -> status blok pada respons /ajax_irs_data/list."""
    html = catalog.get("html", "") if isinstance(catalog, dict) else ""
    soup = BeautifulSoup(html or "", "html.parser")
    blocks: dict[str, dict[str, Any]] = {}

    for div in soup.find_all("div", class_=True):
        classes = div.get("class") or []
        mid = None
        for cls in classes:
            m = re.fullmatch(r"makul_(\d+)", cls)
            if m:
                mid = m.group(1)
                break
        if not mid:
            continue
        text = div.get_text(" ", strip=True)
        blocks[mid] = {
            "makul_id": mid,
            "name": strip_tags(str(div.find("strong") or "")),
            "not_scheduled": bool(div.select_one(".not_scheduled")) or "not_scheduled" in text,
            "selected": div.select_one(".ft-check-circle") is not None,
            "has_exclude": div.select_one(".btn_exclude") is not None,
        }
    return blocks


def _card_day(div: Any) -> str:
    td = div.find_parent("td")
    if td is None:
        return ""
    tr = td.find_parent("tr")
    if tr is None:
        return ""
    cells = tr.find_all(["td", "th"], recursive=False)
    if td not in cells:
        return ""
    idx = cells.index(td)
    prev = tr.find_previous_sibling("tr")
    if prev is None:
        return ""
    prev_cells = prev.find_all(["td", "th"], recursive=False)
    if idx >= len(prev_cells):
        return ""
    label = prev_cells[idx].get_text(" ", strip=True)
    # contoh: "Senin / Monday - 07:00"
    return label.split("/")[0].strip()


def parse_table_cards(table_html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(table_html or "", "html.parser")
    cards: list[dict[str, Any]] = []

    for div in soup.select("div[data-id-mk-smt]"):
        id_smt = (div.get("data-id-mk-smt") or "").strip()
        if not id_smt.isdigit():
            continue
        classes = div.get("class") or []
        action = "add" if "btn_irs" in classes else ("remove" if "btn_unirs" in classes else "none")
        makul_id = ""
        for cls in classes:
            m = re.fullmatch(r"makul_(\d+)", cls)
            if m:
                makul_id = m.group(1)
                break

        title = strip_tags(div.get("data-original-title", ""))
        if not title:
            strong = div.find("strong")
            title = strip_tags(str(strong)) if strong else ""

        fields: dict[str, str] = {}
        lecturers: list[str] = []
        content_html = div.get("data-content", "")
        if content_html:
            dc = BeautifulSoup(content_html, "html.parser")
            for tr in dc.find_all("tr"):
                ths = tr.find_all("th")
                tds = tr.find_all("td")
                if len(ths) == 1 and len(tds) >= 2:
                    fields[ths[0].get_text(" ", strip=True)] = tds[-1].get_text(" ", strip=True)
                elif len(tds) == 1:
                    name = tds[0].get_text(" ", strip=True)
                    if name.startswith("- "):
                        lecturers.append(name[2:].strip().rstrip(","))

        kuota = to_int(fields.get("Kuota kelas"), 0)
        terisi = to_int(fields.get("Kuota terisi"), 0)
        cards.append({
            "id_mk_smt": id_smt,
            "action": action,
            "makul_id": makul_id,
            "name": title,
            "code": fields.get("Kode mata kuliah", ""),
            "class": fields.get("Kelas", ""),
            "day": _card_day(div),
            "start": fields.get("Waktu mulai", ""),
            "end": fields.get("Waktu selesai", ""),
            "room": fields.get("Ruang", ""),
            "quota": kuota,
            "filled": terisi,
            "free": max(0, kuota - terisi) if kuota else 0,
            "lecturers": lecturers,
        })
    return cards


# ---------------------------------------------------------------------------
# Target
# ---------------------------------------------------------------------------

@dataclass
class Target:
    code: str = ""
    name: str = ""
    makul_id: str = ""
    class_pref: str = ""
    priority: int = 50
    allow_other_class: bool = True
    lecturer_pref: list[str] = field(default_factory=list)
    id_mk_smt: str = ""  # ID kelas/penawaran (6 digit) untuk target exact

    def label(self) -> str:
        bits = [self.code or self.name or (f"makul:{self.makul_id}" if self.makul_id else f"kelas:{self.id_mk_smt}")]
        if self.class_pref:
            bits.append(f"kelas {self.class_pref}")
        return " ".join(bits)

    def matches(self, card: dict[str, Any]) -> bool:
        matched = False
        if self.id_mk_smt:
            return str(card.get("id_mk_smt", "")) == str(self.id_mk_smt)
        if self.makul_id:
            return card.get("makul_id") == str(self.makul_id)
        if self.code:
            matched = True
            if card.get("code", "").upper() != self.code.upper():
                return False
        if self.name:
            matched = True
            if self.name.lower() not in card.get("name", "").lower():
                return False
        return matched


def parse_cli_target(spec: str) -> Target:
    parts = spec.split(":")
    ident = parts[0].strip()
    klass = parts[1].strip() if len(parts) > 1 else ""
    priority = to_int(parts[2], 50) if len(parts) > 2 else 50
    if ident.lower().startswith("makul:"):
        ident = ident.split(":", 1)[1]
    if re.fullmatch(r"\d+", ident):
        return Target(makul_id=ident, class_pref=klass, priority=priority)
    if re.fullmatch(r"[A-Za-z]{2,6}\d{6,}", ident):
        return Target(code=ident.upper(), class_pref=klass, priority=priority)
    return Target(name=ident, class_pref=klass, priority=priority)


def load_targets(args: argparse.Namespace) -> list[Target]:
    targets: list[Target] = []
    if args.targets:
        cfg = json.loads(Path(args.targets).read_text(encoding="utf-8"))
        if isinstance(cfg, list):
            cfg = {"targets": cfg}
        for i, item in enumerate(cfg.get("targets", [])):
            if isinstance(item, str):
                targets.append(parse_cli_target(item))
                continue
            class_pref = str(item.get("class") or item.get("kelas") or "").strip()
            targets.append(Target(
                code=str(item.get("code") or "").strip().upper(),
                name=str(item.get("name") or "").strip(),
                makul_id=str(item.get("makul_id") or "").strip(),
                class_pref=class_pref,
                priority=to_int(item.get("priority"), 50 + i),
                allow_other_class=bool(item.get("allow_other_class", True)),
                lecturer_pref=[str(x) for x in item.get("lecturers", item.get("dosen", []))],
            ))
    for spec in args.target or []:
        targets.append(parse_cli_target(spec))
    if not targets:
        raise SystemExit(
            "Belum ada target. Pakai --target 'KODE[:KELAS]' "
            "atau --targets targets.json."
        )
    return sorted(targets, key=lambda t: t.priority)


def resolve_names(client: SiapClient, targets: list[Target]) -> None:
    """Lengkapi makul_id untuk target yang hanya menyebut nama."""
    need = [t for t in targets if t.name and not t.makul_id and not t.code]
    if not need:
        return
    try:
        entries = client.makul_lain()
    except SiapError as exc:
        log(f"peringatan: gagal ambil daftar makul lain untuk resolve nama: {exc}")
        return
    resolved: list[tuple[str, str]] = []
    for item in entries:
        mid = str(item.get("id_trx_mata_kuliah_kurikulum", "")).strip()
        text = str(item.get("text", "")).strip()
        title = re.split(r"\s*\(K\d{4}\)", text)[0].strip()
        if mid and title:
            resolved.append((mid, title))
    for t in need:
        needle = t.name.lower()
        exact = [mid for mid, title in resolved if title.lower() == needle]
        partial = [mid for mid, title in resolved if needle in title.lower()]
        pick = exact[0] if exact else (partial[0] if len(partial) == 1 else "")
        if pick:
            t.makul_id = pick
            log(f"resolve '{t.name}' -> makul_id {pick}")
        else:
            log(f"peringatan: makul_id untuk '{t.name}' belum bisa di-resolve"
                + (f" (kandidat: {partial})" if len(partial) > 1 else ""))


# ---------------------------------------------------------------------------
# Kesiapan katalog / pemilihan kelas
# ---------------------------------------------------------------------------

def resolve_codes_from_table(client: SiapClient, targets: list[Target]) -> None:
    """Cari makul_id dari kartu jadwal yang sedang tampil untuk target berbasis kode."""
    need = [t for t in targets if t.code and not t.makul_id]
    if not need:
        return
    try:
        cards = parse_table_cards(client.table())
    except SiapError as exc:
        log(f"peringatan: gagal ambil /table untuk resolve kode: {exc}")
        return
    for t in need:
        match = next(
            (c for c in cards if c.get("makul_id") and c.get("code", "").upper() == t.code.upper()),
            None,
        )
        if match:
            t.makul_id = match["makul_id"]
            log(f"resolve kode {t.code} -> makul_id {t.makul_id}")


def target_ids(targets: list[Target]) -> tuple[list[str], list[str]]:
    ids: list[str] = []
    for t in targets:
        if t.makul_id and t.makul_id not in ids:
            ids.append(t.makul_id)
    return ids, ids


def fetch_table_cards(client: SiapClient, targets: list[Target],
                      req_ids: list[str], inc_ids: list[str]) -> list[dict[str, Any]]:
    """Ambil kartu; tambahkan /table default jika ada target yang makul_id-nya belum diketahui."""
    cards: list[dict[str, Any]] = []
    if req_ids:
        cards = parse_table_cards(client.table(req_ids, inc_ids))
    if not req_ids or any(not t.makul_id for t in targets):
        seen = {c["id_mk_smt"] for c in cards}
        for c in parse_table_cards(client.table()):
            if c["id_mk_smt"] not in seen:
                cards.append(c)
                seen.add(c["id_mk_smt"])
    return cards


def list_ready(client: SiapClient, targets: list[Target]) -> bool:
    req_ids, inc_ids = target_ids(targets)
    if not req_ids:
        return False
    catalog = client.list_catalog(req_ids, inc_ids)
    blocks = parse_list_blocks(catalog)
    for t in targets:
        if not t.makul_id:
            continue
        block = blocks.get(str(t.makul_id))
        if block and not block["not_scheduled"]:
            return True
    return False


def page_open(client: SiapClient) -> bool:
    html = client.page_irs()
    return "Tidak dalam periode" not in html


def table_ready(client: SiapClient, targets: list[Target]) -> bool:
    req_ids, inc_ids = target_ids(targets)
    cards = fetch_table_cards(client, targets, req_ids, inc_ids)
    return any(any(t.matches(c) for c in cards) for t in targets)


def sort_cards(cards: list[dict[str, Any]], target: Target, prefer_free: bool) -> list[dict[str, Any]]:
    pref = target.class_pref.strip().upper()
    lecturers = [x.lower() for x in target.lecturer_pref]

    def score(c: dict[str, Any]) -> tuple[int, int, int, str, str]:
        s = 0
        if pref:
            if c.get("class", "").upper() == pref:
                s += 10000
            elif not target.allow_other_class:
                s -= 50000
        if lecturers:
            hay = " ".join(c.get("lecturers", [])).lower()
            if any(k in hay for k in lecturers):
                s += 5000
        if prefer_free:
            if c.get("quota", 0) and c.get("filled", 0) >= c.get("quota", 0):
                s -= 2000
            else:
                s += 200
        # kuota bebas lebih besar diutamakan, jam lebih awal diutamakan
        return (s, c.get("free", 0), -to_int(c.get("start", "99:99").replace(":", ""), 9999),
                c.get("start", ""), c.get("class", ""))

    return sorted(cards, key=score, reverse=True)


def candidates_for(target: Target, cards: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    matched = [c for c in cards if target.matches(c)]
    add_cards = [c for c in matched if c["action"] == "add"]
    selected = [c for c in matched if c["action"] == "remove"]
    return add_cards, selected


# ---------------------------------------------------------------------------
# Eksekusi
# ---------------------------------------------------------------------------

def run(args: argparse.Namespace) -> int:
    cfg: dict[str, Any] = {}
    if args.targets:
        raw_cfg = json.loads(Path(args.targets).read_text(encoding="utf-8"))
        if isinstance(raw_cfg, dict):
            cfg = raw_cfg
    poll_seconds = args.poll or float(cfg.get("poll_seconds", 0.4))
    max_wait = args.max_wait if args.max_wait is not None else float(cfg.get("max_wait_seconds", 3600))
    attack_timeout = float(cfg.get("attack_timeout_seconds", 120))
    attempts_per_target = args.attempts or to_int(cfg.get("attempts_per_target"), 8)
    retry_delay = float(cfg.get("retry_delay", 0.25))
    delay_between = float(cfg.get("delay_between_courses", 0.05))
    prefer_free = bool(cfg.get("prefer_free_quota", True))
    period_gate = not args.no_period_gate

    cookies = load_cookies(args)
    client = SiapClient(cookies)
    targets = load_targets(args)

    # Validasi sesi + resolve target berbasis nama
    try:
        client.page_irs()
    except SessionExpired as exc:
        raise SystemExit(str(exc))
    resolve_names(client, targets)
    resolve_codes_from_table(client, targets)
    req_ids, inc_ids = target_ids(targets)
    log(f"target: {', '.join(t.label() for t in targets)}")
    if req_ids:
        log(f"makul_id target: {', '.join(req_ids)}")

    if args.dry_run:
        log("MODE DRY-RUN: tidak ada POST proses_irs.")
        cards = fetch_table_cards(client, targets, req_ids, inc_ids)
        try:
            blocks = parse_list_blocks(client.list_catalog(req_ids, inc_ids)) if req_ids else {}
        except SiapError:
            blocks = {}
        for t in targets:
            add_cards, selected = candidates_for(t, cards)
            block = blocks.get(str(t.makul_id))
            if selected:
                log(f"[SUDAH DIPILIH] {t.label()} -> "
                    + ", ".join(f"{c['code']} kelas {c['class']} id={c['id_mk_smt']}" for c in selected))
            elif add_cards:
                ranked = sort_cards(add_cards, t, prefer_free)
                log(f"[KANDIDAT] {t.label()} ({len(ranked)} kelas bisa diambil):")
                for c in ranked:
                    free = "?" if not c["quota"] else f"{c['filled']}/{c['quota']} (sisa {c['free']})"
                    log(f"  id={c['id_mk_smt']} {c['code']} kelas {c['class']} | "
                        f"{c['day']} {c['start']}-{c['end']} | kuota {free} | {c['name']}")
            elif block and block["not_scheduled"]:
                log(f"[BELUM TERJADWAL] {t.label()} (makul ada, kelas belum dipublikasikan)")
            else:
                log(f"[TIDAK ADA KARTU] {t.label()} (belum muncul di /table)")
        return 0

    if not args.execute:
        raise SystemExit("Gunakan --dry-run untuk preview, atau --execute untuk submit sungguhan.")

    # 1) Tunggu katalog target siap
    if args.wait_open:
        log("menunggu katalog target siap ...")
        deadline = time.time() + max_wait
        last_note = 0.0
        while True:
            if time.time() >= deadline:
                log("timeout menunggu katalog target.")
                return 2
            try:
                ready = list_ready(client, targets) if req_ids else table_ready(client, targets)
                if ready and (not period_gate or page_open(client)):
                    break
                if ready and period_gate:
                    note = "jadwal target sudah muncul; menunggu notice periode hilang"
                else:
                    note = "menunggu jadwal target dipublikasikan"
            except SiapError as exc:
                note = f"poll error: {exc}"
            now = time.time()
            if now - last_note >= 5:
                log(note)
                last_note = now
            time.sleep(max(0.05, poll_seconds))

    # 2) War: submit semua target berurutan sesuai prioritas
    done: set[int] = set()
    attempts: dict[int, int] = {i: 0 for i in range(len(targets))}
    failed_ids: dict[int, set[str]] = {i: set() for i in range(len(targets))}
    attack_deadline = time.time() + attack_timeout
    last_note = 0.0

    while len(done) < len(targets) and time.time() < attack_deadline:
        cards = fetch_table_cards(client, targets, req_ids, inc_ids)
        progressed = False

        for idx, t in enumerate(targets):
            if idx in done:
                continue
            add_cards, selected = candidates_for(t, cards)
            if selected:
                done.add(idx)
                progressed = True
                log(f"[SUDAH ADA] {t.label()} -> "
                    + ", ".join(f"kelas {c['class']} id={c['id_mk_smt']}" for c in selected))
                continue
            if attempts[idx] >= attempts_per_target:
                continue

            pool = [c for c in add_cards if c["id_mk_smt"] not in failed_ids[idx]]
            if not pool and add_cards:
                # Semua kandidat sudah pernah dicoba; coba ulang dari awal.
                failed_ids[idx].clear()
                pool = add_cards
            if not pool:
                continue

            ranked = sort_cards(pool, t, prefer_free)
            card = ranked[0]
            attempts[idx] += 1
            log(f"submit {t.label()} -> {card['code']} kelas {card['class']} "
                f"id={card['id_mk_smt']} ({card['day']} {card['start']}-{card['end']}, "
                f"kuota {card['filled']}/{card['quota']})")
            try:
                resp = client.proses_irs(card["id_mk_smt"])
            except SessionExpired as exc:
                log(str(exc))
                return 3
            except SiapError as exc:
                log(f"  gagal: {exc}")
                failed_ids[idx].add(card["id_mk_smt"])
                time.sleep(max(0.05, retry_delay))
                continue

            status = resp.get("status")
            text = str(resp.get("text", "")).strip()
            if status == 1:
                done.add(idx)
                progressed = True
                log(f"  SUKSES: {text or 'status=1'}")
                time.sleep(max(0.0, delay_between))
            else:
                failed_ids[idx].add(card["id_mk_smt"])
                log(f"  DITOLAK (status={status}): {text or '-'}")
                time.sleep(max(0.05, retry_delay))

        if len(done) < len(targets):
            if not progressed:
                now = time.time()
                if now - last_note >= 5:
                    remaining = [targets[i].label() for i in range(len(targets)) if i not in done]
                    log(f"masih menunggu: {', '.join(remaining)}")
                    last_note = now
            time.sleep(max(0.05, retry_delay))

    # 3) Verifikasi
    try:
        final = client.diambil()
        rows = parse_diambil(final.get("html", ""))
        log(f"verifikasi: total_sks={final.get('total_sks', '?')}, {len(rows)} mata kuliah di IRS")
        codes = {r["code"].upper() for r in rows}
        for idx, t in enumerate(targets):
            ok = False
            if t.code:
                ok = t.code.upper() in codes
            elif t.name:
                ok = any(t.name.lower() in r["name"].lower() for r in rows)
            else:
                # berbasis makul_id: cek kelas yang tadi terpilih lewat kartu
                ok = idx in done
            state = "OK" if (idx in done or ok) else "BELUM"
            log(f"  [{state}] {t.label()}")
    except SiapError as exc:
        log(f"verifikasi gagal: {exc}")

    if len(done) == len(targets):
        log("semua target selesai.")
        return 0
    log(f"selesai sebagian: {len(done)}/{len(targets)} target.")
    return 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Otomasi war IRS SIAP UNDIP (pilih kelas + proses_irs) untuk akun sendiri.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Contoh:\n"
            "  export SIAP_COOKIE='sia_app_session=...; cookiesession1=...'\n"
            "  python3 siap_irs_war.py --target 'TSK1624302:D' --dry-run\n"
            "  python3 siap_irs_war.py --targets irs_targets.json --execute --wait-open\n"
            "  python3 siap_irs_war.py --cookies-json state_siap.json --target 56598:A --dry-run\n"
        ),
    )
    p.add_argument("--cookie", help="string cookie 'a=b; c=d'")
    p.add_argument("--cookies-file", help="file berisi 'nama=nilai' per baris")
    p.add_argument("--cookies-json", help="file storageState Playwright (cookies[])")
    p.add_argument("--targets", help="file JSON daftar target")
    p.add_argument("--target", action="append", help="target: KODE[:KELAS[:PRIORITY]] "
                                                     "atau MAKUL_ID[:KELAS] atau NAMA[:KELAS]")
    p.add_argument("--dry-run", action="store_true", help="tampilkan kandidat kelas tanpa submit")
    p.add_argument("--execute", action="store_true", help="benar-benar POST proses_irs")
    p.add_argument("--wait-open", action="store_true", help="poll sampai target terjadwal / periode buka")
    p.add_argument("--poll", type=float, default=None, help="interval polling detik (default 0.4)")
    p.add_argument("--max-wait", type=float, default=None, help="batas waktu menunggu detik (default 3600)")
    p.add_argument("--attempts", type=int, default=None, help="maks percobaan per target (default 8)")
    p.add_argument("--no-period-gate", action="store_true",
                   help="jangan cek teks 'Tidak dalam periode' di halaman IRS saat --wait-open")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.dry_run and args.execute:
        raise SystemExit("Pilih salah satu: --dry-run atau --execute.")
    try:
        return run(args)
    except KeyboardInterrupt:
        log("dihentikan manual.")
        return 130
    except SessionExpired as exc:
        log(str(exc))
        return 3
    except SiapError as exc:
        log(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

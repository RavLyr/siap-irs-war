#!/usr/bin/env python3
"""siap_irs_tui.py — TUI war IRS SIAP UNDIP untuk akun sendiri.

Dump sekali jadwal (/ajax_irs_data/list + /table), pilih kelas dari terminal
(panah, spasi untuk menandai), lalu submit langsung POST /irs/mhs/irs/proses_irs
tanpa reload tabel 650 KB tiap klik seperti FE.

Cookie: sama seperti siap_irs_war.py
  export SIAP_COOKIE='sia_app_session=...; cookiesession1=...'
  python3 siap_irs_tui.py
  python3 siap_irs_tui.py --cookies-json state_siap.json --watch 56598,56602
"""

from __future__ import annotations

import argparse
import curses
import json
import re
import time
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from bs4 import BeautifulSoup

from siap_irs_war import (
    SiapClient,
    SiapError,
    SessionExpired,
    Target,
    load_cookies,
    parse_cli_target,
    parse_diambil,
    parse_list_blocks,
    parse_table_cards,
    to_int,
)

TABS = ("Kelas", "Belum terjadwal", "IRS dipilih")


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

@dataclass
class CourseInfo:
    makul_id: str = ""
    name: str = ""
    sks: int = 0
    smt: int = 0
    kind: str = ""
    selected: bool = False
    not_scheduled: bool = False


@dataclass
class ClassItem:
    id_mk_smt: str = ""
    makul_id: str = ""
    name: str = ""
    code: str = ""
    klass: str = ""
    day: str = ""
    start: str = ""
    end: str = ""
    room: str = ""
    quota: int = 0
    filled: int = 0
    free: int = 0
    lecturers: list[str] = field(default_factory=list)
    action: str = "add"  # add = bisa diambil, remove = sudah dipilih

    def get(self, key: str, default: Any = None) -> Any:
        """Adapter agar ClassItem cocok dengan Target.matches (dict card)."""
        return getattr(self, key, default)


def parse_courses(catalog: dict[str, Any]) -> dict[str, CourseInfo]:
    out: dict[str, CourseInfo] = {}
    soup = BeautifulSoup((catalog or {}).get("html") or "", "html.parser")
    for div in soup.find_all("div", class_=True):
        mid = ""
        for cls in div.get("class") or []:
            m = re.fullmatch(r"makul_(\d+)", cls)
            if m:
                mid = m.group(1)
                break
        if not mid:
            continue
        strong = div.find("strong")
        name = strong.get_text(" ", strip=True) if strong else ""
        meta = ""
        span = div.find("span", class_=lambda c: c and "float-right" in (c if isinstance(c, str) else " ".join(c)))
        if span:
            meta = span.get_text(" ", strip=True)
        m_sks = re.search(r"(\d+)\s*SKS", meta)
        m_smt = re.search(r"SMT\s*(\d+)", meta)
        kind = "WAJIB" if "WAJIB" in meta else ("PILIHAN" if "PILIHAN" in meta else "")
        not_sched = div.select_one(".not_scheduled") is not None
        selected = div.select_one(".ft-check-circle") is not None
        info = CourseInfo(
            makul_id=mid, name=name,
            sks=int(m_sks.group(1)) if m_sks else 0,
            smt=int(m_smt.group(1)) if m_smt else 0,
            kind=kind, selected=selected, not_scheduled=not_sched,
        )
        prev = out.get(mid)
        if prev:
            # Gabung dua respons /list (default + watch).
            info.selected = prev.selected or selected
            info.not_scheduled = prev.not_scheduled or not_sched
            if not info.name:
                info.name = prev.name
            if not info.sks:
                info.sks = prev.sks
            if not info.smt:
                info.smt = prev.smt
            if not info.kind:
                info.kind = prev.kind
        out[mid] = info
    return out


def item_from_card(card: dict[str, Any]) -> ClassItem:
    return ClassItem(
        id_mk_smt=str(card.get("id_mk_smt", "")),
        makul_id=str(card.get("makul_id", "")),
        name=str(card.get("name", "")),
        code=str(card.get("code", "")),
        klass=str(card.get("class", "")),
        day=str(card.get("day", "")),
        start=str(card.get("start", "")),
        end=str(card.get("end", "")),
        room=str(card.get("room", "")),
        quota=int(card.get("quota", 0) or 0),
        filled=int(card.get("filled", 0) or 0),
        free=int(card.get("free", 0) or 0),
        lecturers=[str(x) for x in card.get("lecturers", []) or []],
        action=str(card.get("action", "add")),
    )


# ---------------------------------------------------------------------------
# State & fetch
# ---------------------------------------------------------------------------

class App:
    def __init__(self, args: argparse.Namespace, client: SiapClient):
        self.args = args
        self.client = client
        self.watch_ids: list[str] = list(args.watch)
        self.courses: dict[str, CourseInfo] = {}
        self.classes: list[ClassItem] = []
        self.diambil_rows: list[dict[str, Any]] = []
        self.total_sks: int = 0
        self.period_closed: bool = True
        self.fetch_ms: float = 0.0
        self.last_fetch: float = 0.0
        self.session_dead: bool = False
        self.marks: dict[str, ClassItem] = {}
        self.filter_text: str = ""
        self.tab: int = 0
        self.cursor: list[int] = [0, 0, 0]
        self.scroll: list[int] = [0, 0, 0]
        self.rows: list[tuple[str, Any]] = []
        self.logs: list[str] = []
        self.sig: tuple[int, int, int] | None = None
        self.stdscr: Any = None
        self.color: bool = False
        self.plan: list[Target] = list(getattr(args, "plan_targets", []) or [])
        self.plan_disabled: bool = False
        self.plan_satisfied: int = 0
        self.plan_total: int = len(self.plan)
        self.auto_submit_done: bool = False

    # -- logging --------------------------------------------------------
    def log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.logs.append(f"[{stamp}] {msg}")
        del self.logs[:-50]

    # -- fetch ----------------------------------------------------------
    def fetch(self) -> None:
        if self.session_dead:
            self.session_dead = False
        t0 = time.perf_counter()
        watch = self.watch_ids

        page = self.client.page_irs()
        self.period_closed = "Tidak dalam periode" in page

        courses = parse_courses(self.client.list_catalog())
        if watch:
            courses.update({**courses, **parse_courses(self.client.list_catalog(watch, watch))})
        self.courses = courses

        cards: dict[str, ClassItem] = {}
        for c in parse_table_cards(self.client.table()):
            it = item_from_card(c)
            cards[it.id_mk_smt] = it
        if watch:
            for c in parse_table_cards(self.client.table(watch, watch)):
                it = item_from_card(c)
                cards[it.id_mk_smt] = it
        self.classes = list(cards.values())

        di = self.client.diambil()
        self.total_sks = int(di.get("total_sks", 0) or 0)
        self.diambil_rows = parse_diambil(di.get("html", ""))

        self.fetch_ms = (time.perf_counter() - t0) * 1000.0
        self.last_fetch = time.time()
        self.apply_plan()
        self.rebuild()

    def apply_plan(self, force: bool = False) -> None:
        """Tandai otomatis kelas untuk target spoiler (file --plan)."""
        if not self.plan:
            return
        if self.plan_disabled:
            return
        satisfied = 0
        changed = 0
        for tgt in self.plan:
            matched = [c for c in self.classes if tgt.matches(c)]
            if any(c.action != "add" for c in matched):
                satisfied += 1
                continue
            if any(tgt.matches(mk) for mk in self.marks.values()):
                satisfied += 1
                continue
            adds = [c for c in matched if c.action == "add"]
            if not adds:
                continue
            pref = (tgt.class_pref or "").strip().upper()
            if pref:
                pool = [c for c in adds if c.klass.upper() == pref]
                if not pool and tgt.allow_other_class:
                    pool = adds
            else:
                pool = adds
            if not pool:
                continue
            best = sorted(
                pool,
                key=lambda c: (0 if (c.quota and c.free > 0) else 1, -c.free, c.klass or "Z"),
            )[0]
            for mid, mk in list(self.marks.items()):
                if mk.makul_id == best.makul_id:
                    del self.marks[mid]
            self.marks[best.id_mk_smt] = best
            satisfied += 1
            changed += 1
            self.log(f"plan tandai {best.code or best.name} kelas {best.klass} "
                     f"(id={best.id_mk_smt}, sisa {best.free}/{best.quota})")
        self.plan_satisfied = satisfied
        if changed == 0 and force:
            self.log(f"plan: {satisfied}/{len(self.plan)} target siap ditandai")

    def maybe_auto_submit(self) -> None:
        if not (self.args.auto_submit and self.plan and not self.plan_disabled):
            return
        if self.auto_submit_done:
            return
        if self.plan_total and self.plan_satisfied >= self.plan_total and self.marks:
            self.auto_submit_done = True
            self.log(f"plan lengkap ({self.plan_satisfied}/{self.plan_total}) — auto-submit {len(self.marks)} kelas")
            self.submit(ask=False)

    def refresh_diambil_only(self) -> None:
        di = self.client.diambil()
        self.total_sks = int(di.get("total_sks", 0) or 0)
        self.diambil_rows = parse_diambil(di.get("html", ""))

    # -- rows -----------------------------------------------------------
    def _course_of(self, mid: str) -> CourseInfo:
        info = self.courses.get(mid)
        if info:
            return info
        card = next((c for c in self.classes if c.makul_id == mid), None)
        return CourseInfo(makul_id=mid, name=card.name if card else "", sks=0)

    def grouped_classes(self) -> list[tuple[CourseInfo, list[ClassItem]]]:
        groups: dict[str, list[ClassItem]] = {}
        for c in self.classes:
            groups.setdefault(c.makul_id, []).append(c)
        key = self.filter_text.strip().lower()

        def match_class(c: ClassItem, info: CourseInfo) -> bool:
            if not key:
                return True
            hay = " ".join([c.name, c.code, c.klass, c.makul_id, c.day, info.name, info.kind])
            return key in hay.lower()

        out: list[tuple[CourseInfo, list[ClassItem]]] = []
        for mid, items in groups.items():
            info = self._course_of(mid)
            head_hit = bool(key) and key in " ".join([info.name, mid, info.kind, info.code if hasattr(info, "code") else ""]).lower()
            kept = items if (not key or head_hit) else [c for c in items if match_class(c, info)]
            if not kept:
                continue
            kept.sort(key=lambda c: (0 if c.action == "add" else 1, c.klass or "Z", c.id_mk_smt))
            out.append((info, kept))
        out.sort(key=lambda p: (
            0 if any(c.action == "add" for c in p[1]) else 1,
            (self._course_of(p[0].makul_id).name or "").lower(),
        ))
        return out

    def rebuild(self) -> None:
        rows: list[tuple[str, Any]] = []
        key = self.filter_text.strip().lower()

        if self.tab == 0:
            for info, items in self.grouped_classes():
                add_n = sum(1 for c in items if c.action == "add")
                rem_n = sum(1 for c in items if c.action != "add")
                sks = f"{info.sks} SKS" if info.sks else ""
                head = f"-- {info.name or items[0].name} [{info.makul_id}] {sks} | tersedia {add_n} | dipilih {rem_n}"
                rows.append(("header", head))
                for c in items:
                    rows.append(("class", c))
        elif self.tab == 1:
            mids: set[str] = set()
            for mid, info in self.courses.items():
                if info.not_scheduled:
                    mids.add(mid)
            for mid in self.watch_ids:
                if mid in self.courses and mid not in mids:
                    mids.add(mid)
            have_cards = {c.makul_id for c in self.classes}
            for mid, info in self.courses.items():
                if mid not in have_cards and not info.selected:
                    mids.add(mid)
            for mid in sorted(mids, key=lambda m: (self.courses.get(m, CourseInfo()).name or "").lower()):
                info = self.courses.get(mid)
                if not info:
                    continue
                if key and key not in f"{info.name} {mid} {info.kind}".lower():
                    continue
                rows.append(("info", {"kind": "course", "info": info}))
        else:
            for r in self.diambil_rows:
                if key and key not in f"{r.get('code','')} {r.get('name','')} {r.get('class','')}".lower():
                    continue
                rows.append(("info", {"kind": "irs", "row": r}))

        self.rows = rows

        # Jaga cursor tetap valid & di baris yang bisa dipilih.
        sel_idx = [i for i, r in enumerate(rows) if r[0] in ("class", "info")]
        cur = self.cursor[self.tab]
        if not sel_idx:
            self.cursor[self.tab] = 0
            self.scroll[self.tab] = 0
        else:
            cur = min(max(0, cur), len(rows) - 1)
            if cur not in sel_idx:
                cur = min(sel_idx, key=lambda i: abs(i - cur))
            self.cursor[self.tab] = cur
            self.scroll[self.tab] = min(self.scroll[self.tab], max(0, len(rows) - 1))
        self.sig = (
            sum(1 for c in self.classes if c.action == "add"),
            sum(1 for c in self.classes if c.action != "add"),
            len(self.diambil_rows),
        )

    # -- actions --------------------------------------------------------
    def current_row(self) -> tuple[str, Any] | None:
        i = self.cursor[self.tab]
        if 0 <= i < len(self.rows):
            return self.rows[i]
        return None

    def move(self, delta: int) -> None:
        rows = self.rows
        if not rows:
            return
        sel_idx = [i for i, r in enumerate(rows) if r[0] in ("class", "info")]
        if not sel_idx:
            return
        cur = self.cursor[self.tab]
        if cur in sel_idx:
            pos = sel_idx.index(cur)
        else:
            pos = 0
        pos = max(0, min(len(sel_idx) - 1, pos + delta))
        self.cursor[self.tab] = sel_idx[pos]

    def move_home_end(self, end: bool) -> None:
        sel_idx = [i for i, r in enumerate(self.rows) if r[0] in ("class", "info")]
        if sel_idx:
            self.cursor[self.tab] = sel_idx[-1] if end else sel_idx[0]

    def toggle_mark(self) -> None:
        row = self.current_row()
        if not row or row[0] != "class" or self.tab != 0:
            return
        item: ClassItem = row[1]
        if item.action != "add":
            self.log(f"{item.code or item.name} kelas {item.klass} sudah dipilih; tidak perlu submit")
            return
        if item.id_mk_smt in self.marks:
            del self.marks[item.id_mk_smt]
            self.log(f"batal tandai {item.code or item.name} kelas {item.klass}")
            if self.plan and not self.plan_disabled:
                self.plan_disabled = True
                self.log("plan auto nonaktif (manual); tekan p untuk aktifkan lagi")
            return
        for mid, marked in list(self.marks.items()):
            if marked.makul_id == item.makul_id:
                del self.marks[mid]
        self.marks[item.id_mk_smt] = item
        if self.plan and not self.plan_disabled:
            self.plan_disabled = True
            self.log("plan auto nonaktif (manual); tekan p untuk aktifkan lagi")
        self.log(f"tandai {item.code or item.name} kelas {item.klass} (id={item.id_mk_smt}, sisa {item.free})")

    def auto_pick(self) -> None:
        groups = self.grouped_classes()
        picked = 0
        for info, items in groups:
            adds = [c for c in items if c.action == "add"]
            if not adds:
                continue
            best = sorted(
                adds,
                key=lambda c: (0 if (c.quota and c.free > 0) else 1, -c.free, c.klass or "Z"),
            )[0]
            for mid, marked in list(self.marks.items()):
                if marked.makul_id == best.makul_id:
                    del self.marks[mid]
            self.marks[best.id_mk_smt] = best
            picked += 1
        if self.plan and not self.plan_disabled and picked:
            self.plan_disabled = True
            self.log("plan auto nonaktif (auto-pick manual); tekan p untuk aktifkan lagi")
        self.log(f"auto-pick {picked} kelas (sisa kuota terbesar, kelas A diutamakan)")

    def clear_marks(self) -> None:
        n = len(self.marks)
        self.marks.clear()
        if self.plan and not self.plan_disabled and n:
            self.plan_disabled = True
            self.log("plan auto nonaktif (clear manual); tekan p untuk aktifkan lagi")
        self.log(f"hapus {n} tanda")

    def submit(self, ask: bool = True) -> None:
        if not self.marks:
            self.log("belum ada kelas ditandai (spasi / A untuk auto-pick)")
            return
        if self.session_dead:
            self.log("sesi habis; ganti cookie lalu jalankan ulang")
            return
        items = sorted(
            self.marks.values(),
            key=lambda c: (self._course_of(c.makul_id).name.lower(), c.klass),
        )
        names = ", ".join(f"{c.code or c.name}:{c.klass}" for c in items)
        if ask and not self.confirm(f"Submit {len(items)} kelas? {names}"):
            self.log("submit dibatalkan")
            return

        ok = 0
        fail = 0
        delay = max(0.0, float(self.args.delay))
        for item in items:
            if self.session_dead:
                break
            t0 = time.perf_counter()
            try:
                resp = self.client.proses_irs(item.id_mk_smt)
            except SessionExpired as exc:
                self.session_dead = True
                self.log(f"SESI HABIS: {exc}")
                break
            except SiapError as exc:
                fail += 1
                self.log(f"ERROR {item.code} {item.klass}: {exc}")
                continue
            ms = (time.perf_counter() - t0) * 1000.0
            status = resp.get("status")
            text = str(resp.get("text", "")).strip()
            if status == 1:
                ok += 1
                item.action = "remove"
                self.marks.pop(item.id_mk_smt, None)
                self.log(f"OK {item.code or item.name} kelas {item.klass} ({ms:.0f}ms) {text}")
            else:
                fail += 1
                self.log(f"DITOLAK {item.code or item.name} kelas {item.klass} ({ms:.0f}ms): {text or 'status=' + str(status)}")
            if delay:
                time.sleep(delay)
            self.draw()
            self.stdscr.refresh()
        try:
            self.refresh_diambil_only()
        except (SiapError, SessionExpired) as exc:
            self.log(f"refresh diambil gagal: {exc}")
        self.rebuild()
        self.log(f"selesai submit: {ok} sukses, {fail} gagal. total_sks={self.total_sks}, {len(self.diambil_rows)} MK")

    def prompt_filter(self) -> None:
        self.stdscr.timeout(-1)
        H, W = self.stdscr.getmaxyx()
        y = H - 2
        curses.echo()
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        self.stdscr.move(y, 0)
        self.stdscr.clrtoeol()
        label = "filter (kosongkan=hapus): "
        self.stdscr.addnstr(y, 0, label, W - 1)
        self.stdscr.refresh()
        try:
            raw = self.stdscr.getstr(y, min(len(label), W - 2), 60)
            value = raw.decode("utf-8", "replace").strip()
            self.filter_text = value
            self.log(f"filter: '{value}'" if value else "filter dihapus")
        except curses.error:
            pass
        curses.noecho()
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.stdscr.timeout(200)
        self.cursor[self.tab] = 0
        self.scroll[self.tab] = 0
        self.rebuild()

    def confirm(self, prompt: str) -> bool:
        H, W = self.stdscr.getmaxyx()
        bw = min(W - 4, 78)
        bh = 5
        y = max(0, (H - bh) // 2)
        x = max(0, (W - bw) // 2)
        self.stdscr.timeout(-1)
        try:
            self.stdscr.addnstr(y, x, "+" + "-" * (bw - 2) + "+", bw)
            msg = prompt[: bw - 4]
            self.stdscr.addnstr(y + 1, x, "| " + msg.ljust(bw - 4) + " |", bw)
            self.stdscr.addnstr(y + 2, x, "| " + " ".ljust(bw - 4) + " |", bw)
            self.stdscr.addnstr(y + 3, x, "| " + "[y] submit   [n] batal".ljust(bw - 4) + " |", bw)
            self.stdscr.addnstr(y + 4, x, "+" + "-" * (bw - 2) + "+", bw)
            self.stdscr.refresh()
        except curses.error:
            pass
        ans = False
        while True:
            ch = self.stdscr.getch()
            if ch in (ord("y"), ord("Y")):
                ans = True
                break
            if ch in (ord("n"), ord("N"), ord("q"), 27, 10, 13):
                break
        self.stdscr.timeout(200)
        return ans

    # -- drawing --------------------------------------------------------
    def _init_colors(self) -> None:
        self.color = curses.has_colors()
        if not self.color:
            return
        curses.start_color()
        try:
            curses.use_default_colors()
        except curses.error:
            pass
        curses.init_pair(1, curses.COLOR_BLACK, curses.COLOR_CYAN)   # title
        curses.init_pair(2, curses.COLOR_CYAN, -1)                    # header
        curses.init_pair(3, curses.COLOR_GREEN, -1)                   # ok/mark
        curses.init_pair(4, curses.COLOR_RED, -1)                     # full/closed
        curses.init_pair(5, curses.COLOR_YELLOW, -1)                  # warning
        curses.init_pair(6, curses.COLOR_MAGENTA, -1)                 # accent
        curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_WHITE)   # highlight

    def _attr(self, pair: int, bold: bool = False, dim: bool = False, rev: bool = False) -> int:
        if self.color:
            a = curses.color_pair(pair)
        else:
            a = {
                1: curses.A_REVERSE,
                2: curses.A_BOLD,
                3: curses.A_BOLD,
                4: curses.A_BOLD,
                5: curses.A_BOLD,
                6: curses.A_DIM,
                7: curses.A_REVERSE,
            }.get(pair, 0)
        if bold:
            a |= curses.A_BOLD
        if dim:
            a |= curses.A_DIM
        if rev:
            a |= curses.A_REVERSE
        return a

    def _put(self, y: int, x: int, text: str, attr: int = 0, maxw: int | None = None) -> None:
        H, W = self.stdscr.getmaxyx()
        if y < 0 or y >= H or x < 0 or x >= W:
            return
        limit = (W - x - 1) if maxw is None else min(maxw, W - x - 1)
        if limit <= 0:
            return
        try:
            self.stdscr.addnstr(y, x, text[:limit], limit, attr)
        except curses.error:
            pass

    def _detail_lines(self) -> list[tuple[str, int]]:
        row = self.current_row()
        if not row:
            return [("(daftar kosong)", self._attr(6))]
        kind, obj = row
        out: list[tuple[str, int]] = []
        a_lbl = self._attr(2)
        a_val = 0
        a_dim = self._attr(6)
        a_ok = self._attr(3)
        a_warn = self._attr(5)
        a_bad = self._attr(4)

        def add(k: str, v: str, attr_val: int = a_val) -> None:
            out.append((f"{k:<10}: {v}", attr_val))

        if kind == "class":
            c: ClassItem = obj
            info = self._course_of(c.makul_id)
            out.append((f"{info.name or c.name}", self._attr(2, bold=True)))
            out.append(("", 0))
            add("Kode", c.code or "-")
            add("SKS", f"{info.sks or '-'}  ({info.kind or '-'}, SMT {info.smt or '-'})")
            add("Makul ID", c.makul_id)
            add("Kelas", c.klass or "-")
            add("Hari", c.day or "-")
            add("Waktu", f"{c.start[:5]} - {c.end[:5]}" if c.start else "-")
            add("Ruang", c.room or "-")
            if c.quota:
                qattr = a_ok if c.free > 0 else a_bad
                add("Kuota", f"{c.filled}/{c.quota} (sisa {c.free})", qattr)
            else:
                add("Kuota", "-")
            dosen = "; ".join(c.lecturers) if c.lecturers else "-"
            out.append((f"Dosen     : {dosen}", a_val))
            add("ID SMT", c.id_mk_smt)
            if c.action == "add":
                if c.id_mk_smt in self.marks:
                    out.append(("Status    : DITANDAI -> Enter untuk submit", a_ok))
                else:
                    out.append(("Status    : tersedia (spasi = tandai)", a_ok))
            else:
                out.append(("Status    : SUDAH DIPILIH di IRS", a_dim))
            if not c.free and c.quota:
                out.append(("Catatan   : kuota penuh (bisa dicoba submit)", a_warn))
        elif kind == "info" and isinstance(obj, dict) and obj.get("kind") == "course":
            info: CourseInfo = obj["info"]
            out.append((f"{info.name}", self._attr(2, bold=True)))
            out.append(("", 0))
            add("Makul ID", info.makul_id)
            add("SKS", f"{info.sks or '-'}  ({info.kind or '-'}, SMT {info.smt or '-'})")
            if info.not_scheduled:
                out.append(("Status    : BELUM TERJADWAL / belum ada kelas", a_warn))
            elif info.selected:
                out.append(("Status    : sudah dipilih di IRS", a_dim))
            else:
                out.append(("Status    : makul ada, kelas belum muncul di /table", a_warn))
            add("Sumber", "list kurikulum / requested_makul")
        elif kind == "info" and isinstance(obj, dict) and obj.get("kind") == "irs":
            r = obj["row"]
            out.append((f"{r.get('name', '')}", self._attr(2, bold=True)))
            out.append(("", 0))
            add("Kode", r.get("code", "-"))
            add("Kelas", r.get("class", "-"))
            add("SKS", r.get("sks", "-"))
            add("ID SMT", r.get("id_mk_smt", "-"))
            out.append(("Status    : SUDAH DIPILIH di IRS", a_ok))
        return out

    def draw(self) -> None:
        s = self.stdscr
        if s is None:
            return
        s.erase()
        H, W = s.getmaxyx()
        if H < 14 or W < 60:
            self._put(0, 0, "Terminal terlalu kecil (minimal 60x14). Resize atau tekan q.", 0)
            s.refresh()
            return

        # Row 0: title
        title = " SIAP IRS WAR — pilih kelas lalu submit langsung (tanpa FE) "
        self._put(0, 0, title.ljust(W - 1), self._attr(1))

        add_n = sum(1 for c in self.classes if c.action == "add")
        rem_n = sum(1 for c in self.classes if c.action != "add")
        gate = "TUTUP" if self.period_closed else "BUKA"
        gate_attr = self._attr(4 if self.period_closed else 3, bold=True)
        auto = f"auto {self.args.auto_sec:g}s" if self.args.auto_sec else "auto off"
        st = (f" SKS {self.total_sks} | MK {len(self.diambil_rows)} | tersedia {add_n} kelas | "
              f"dipilih {rem_n} | periode IRS: ")
        self._put(1, 0, st, 0)
        self._put(1, len(st) + 1, gate, gate_attr)
        tail = f" | fetch {self.fetch_ms:.0f}ms | {auto} | watch {len(self.watch_ids)}"
        if self.plan:
            tail = (f" | plan {self.plan_satisfied}/{self.plan_total}"
                    + (" (manual)" if self.plan_disabled else "") + tail)
        self._put(1, len(st) + len(gate) + 1, tail, self._attr(6))

        # Row 2: tabs
        x = 0
        for i, name in enumerate(TABS):
            label = f" [{i + 1}] {name} "
            attr = self._attr(1) if i == self.tab else (self._attr(2) if self.color else 0)
            self._put(2, x, label, attr)
            x += len(label) + 1

        # Row 3: marks + filter
        marks = ", ".join(
            f"{c.code or c.name}:{c.klass}" for c in list(self.marks.values())[:6]
        )
        extra = f" (+{len(self.marks) - 6})" if len(self.marks) > 6 else ""
        ctx = f" Tandai: {len(self.marks)}"
        if marks:
            ctx += f" [{marks}{extra}]"
        if self.filter_text:
            ctx += f"  |  filter: '{self.filter_text}'"
        if self.args.auto_sec:
            nxt = max(0.0, self.last_fetch + self.args.auto_sec - time.time())
            ctx += f"  |  refresh {nxt:.1f}s"
        self._put(3, 0, ctx, self._attr(5 if self.marks else 6))

        # Layout
        main_top = 4
        log_rows = 3
        help_row = H - 1
        sep_row = H - 2
        logs_top = H - 2 - log_rows
        main_h = logs_top - main_top
        left_w = max(38, min(int(W * 0.60), W - 24))
        right_x = left_w + 2
        right_w = W - right_x - 1

        # Divider
        for y in range(main_top, logs_top):
            self._put(y, left_w, "|", self._attr(6))

        # Left list
        rows = self.rows
        cur = self.cursor[self.tab]
        scroll = self.scroll[self.tab]
        if cur < scroll:
            scroll = cur
        if cur >= scroll + main_h:
            scroll = cur - main_h + 1
        scroll = max(0, min(scroll, max(0, len(rows) - main_h)))
        self.scroll[self.tab] = scroll

        if not rows:
            self._put(main_top, 1, "(kosong — tekan r untuk refresh, atau / untuk hapus filter)",
                      self._attr(6), left_w - 1)
        for vi in range(main_h):
            ri = scroll + vi
            if ri >= len(rows):
                break
            kind, obj = rows[ri]
            y = main_top + vi
            if kind == "header":
                text = str(obj)
                self._put(y, 0, text, self._attr(2, bold=True), left_w - 1)
            elif kind == "class":
                c: ClassItem = obj
                mark = "[x]" if c.id_mk_smt in self.marks else "[ ]"
                state = "" if c.action == "add" else " (ok)"
                free = f"sisa {c.free}/{c.quota}" if c.quota else "kuota ?"
                txt = (f" {mark}{state} {c.code or c.name} | {c.name} | kls {c.klass} | "
                       f"{c.day[:3]} {c.start[:5]}-{c.end[:5]} | {free} | {c.id_mk_smt}")
                attr = 0
                if c.action != "add":
                    attr = self._attr(6)
                elif c.id_mk_smt in self.marks:
                    attr = self._attr(3, bold=True)
                elif not c.free and c.quota:
                    attr = self._attr(4)
                if ri == cur and self.tab == 0:
                    attr = self._attr(7)
                    txt = txt.ljust(left_w - 1)
                self._put(y, 0, txt, attr, left_w - 1)
            else:
                # info rows: tab1 course / tab2 irs
                if isinstance(obj, dict) and obj.get("kind") == "course":
                    info: CourseInfo = obj["info"]
                    stt = "belum terjadwal" if info.not_scheduled else (
                        "sudah dipilih" if info.selected else "belum ada kelas")
                    txt = f" - {info.name} [{info.makul_id}] {info.sks or '-'} SKS | {stt}"
                    attr = self._attr(5) if info.not_scheduled else self._attr(2)
                else:
                    r = obj.get("row", {}) if isinstance(obj, dict) else {}
                    txt = (f" {r.get('code', '')} | {r.get('name', '')} | kls {r.get('class', '')} | "
                           f"{r.get('sks', '')} SKS | {r.get('id_mk_smt', '')}")
                    attr = self._attr(3)
                if ri == cur and self.tab != 0:
                    attr = self._attr(7)
                    txt = txt.ljust(left_w - 1)
                self._put(y, 0, txt, attr, left_w - 1)

        # Right detail
        dy = main_top
        self._put(main_top, right_x, "DETAIL", self._attr(2, bold=True), right_w)
        dy += 1
        for text, attr in self._detail_lines():
            if dy >= logs_top:
                break
            wrapped = textwrap.wrap(text, width=max(10, right_w - 1)) or [""]
            for wl in wrapped:
                if dy >= logs_top:
                    break
                self._put(dy, right_x, wl, attr, right_w)
                dy += 1

        # Log panel
        self._put(sep_row, 0, "-" * (W - 1), self._attr(6))
        vis_logs = self.logs[-log_rows:]
        for i in range(log_rows):
            y = logs_top + i
            txt = vis_logs[i] if i < len(vis_logs) else ""
            self._put(y, 0, txt, self._attr(6) if txt else 0, W - 1)

        # Help
        help_txt = (" ↑↓ pilih  Spasi tandai  A auto-pick  u clear  p plan  Enter submit  "
                    "1/2/3 atau Tab tab  / filter  c clear  r refresh  q keluar ")
        self._put(help_row, 0, help_txt, self._attr(1))
        s.refresh()

    # -- loop -----------------------------------------------------------
    def run(self) -> int:
        self.stdscr = curses.initscr()
        curses.noecho()
        curses.cbreak()
        self.stdscr.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self._init_colors()
        self.stdscr.timeout(200)
        self.fetch()
        self.log(f"fetch awal {self.fetch_ms:.0f}ms: {len(self.classes)} kartu, "
                 f"{sum(1 for c in self.classes if c.action == 'add')} tersedia, SKS {self.total_sks}")
        self.maybe_auto_submit()
        dirty = True
        try:
            while True:
                if dirty or self.args.auto_sec:
                    self.draw()
                    dirty = False
                ch = self.stdscr.getch()
                if ch == -1:
                    if self.args.auto_sec and (time.time() - self.last_fetch) >= self.args.auto_sec:
                        try:
                            old = self.sig
                            self.fetch()
                            if old != self.sig:
                                self.log(f"auto-refresh: {len(self.classes)} kartu, "
                                         f"{sum(1 for c in self.classes if c.action == 'add')} tersedia")
                            self.maybe_auto_submit()
                        except SessionExpired as exc:
                            self.session_dead = True
                            self.log(f"SESI HABIS: {exc}")
                        except SiapError as exc:
                            self.log(f"refresh error: {exc}")
                        dirty = True
                    else:
                        # update countdown only
                        if self.args.auto_sec:
                            dirty = True
                    continue

                if ch in (ord("q"), ord("Q")):
                    break
                elif ch in (curses.KEY_UP, ord("k")):
                    self.move(-1)
                elif ch in (curses.KEY_DOWN, ord("j")):
                    self.move(1)
                elif ch in (curses.KEY_PPAGE,):
                    self.move(-10)
                elif ch in (curses.KEY_NPAGE,):
                    self.move(10)
                elif ch in (curses.KEY_HOME, ord("g")):
                    self.move_home_end(False)
                elif ch in (curses.KEY_END, ord("G")):
                    self.move_home_end(True)
                elif ch in (ord("1"), ord("2"), ord("3")):
                    self.tab = int(chr(ch)) - 1
                elif ch == 9:  # Tab
                    self.tab = (self.tab + 1) % len(TABS)
                elif ch in (ord(" "),):
                    self.toggle_mark()
                elif ch in (ord("a"),):
                    self.auto_pick()
                elif ch in (ord("u"),):
                    self.clear_marks()
                elif ch in (ord("p"),):
                    if not self.plan:
                        self.log("tidak ada --plan; pakai --plan targets.json saat start")
                    else:
                        self.plan_disabled = False
                        self.auto_submit_done = False
                        self.apply_plan()
                        self.rebuild()
                        self.log(f"plan aktif: {self.plan_satisfied}/{self.plan_total} target ditandai")
                elif ch in (10, 13, curses.KEY_ENTER):
                    self.submit()
                elif ch in (ord("r"), ord("R")):
                    try:
                        self.fetch()
                        self.log(f"refresh {self.fetch_ms:.0f}ms: {sum(1 for c in self.classes if c.action == 'add')} kelas tersedia, SKS {self.total_sks}")
                        self.maybe_auto_submit()
                    except SessionExpired as exc:
                        self.session_dead = True
                        self.log(f"SESI HABIS: {exc}")
                    except SiapError as exc:
                        self.log(f"refresh error: {exc}")
                elif ch in (ord("/"),):
                    self.prompt_filter()
                elif ch in (ord("c"),):
                    self.filter_text = ""
                    self.cursor[self.tab] = 0
                    self.scroll[self.tab] = 0
                    self.rebuild()
                    self.log("filter dihapus")
                elif ch in (curses.KEY_RESIZE,):
                    pass
                else:
                    continue
                dirty = True
        except KeyboardInterrupt:
            pass
        finally:
            try:
                curses.curs_set(1)
            except curses.error:
                pass
            try:
                self.stdscr.keypad(False)
            except curses.error:
                pass
            curses.nocbreak()
            curses.echo()
            curses.endwin()
        return 0


# ---------------------------------------------------------------------------
# Snapshot (non-TUI, untuk verifikasi/scripting)
# ---------------------------------------------------------------------------

def snapshot(app: App) -> None:
    app.fetch()
    print(f"# fetch {app.fetch_ms:.0f}ms | SKS {app.total_sks} | MK {len(app.diambil_rows)} | "
          f"kelas {len(app.classes)} | periode {'TUTUP' if app.period_closed else 'BUKA'} | "
          f"watch {app.watch_ids}")
    if app.plan:
        print(f"# plan {app.plan_satisfied}/{app.plan_total} target siap "
              f"{'(manual)' if app.plan_disabled else ''}")
    for tab_i, name in enumerate(TABS):
        app.tab = tab_i
        app.rebuild()
        print(f"\n## [{tab_i + 1}] {name}  ({len(app.rows)} baris)")
        for row in app.rows:
            if row[0] == "header":
                print(" ", row[1])
            elif row[0] == "class":
                c: ClassItem = row[1]
                free = f"sisa {c.free}/{c.quota}" if c.quota else "kuota ?"
                print(f"    [{'x' if c.id_mk_smt in app.marks else ' '}] {c.code or c.name} | {c.name} | "
                      f"kls {c.klass} | {c.day} {c.start[:5]}-{c.end[:5]} | {free} | "
                      f"{c.action} | id={c.id_mk_smt}")
            else:
                obj = row[1]
                if obj.get("kind") == "course":
                    info: CourseInfo = obj["info"]
                    print(f"    - {info.name} [{info.makul_id}] {info.sks} SKS | "
                          f"selected={info.selected} not_scheduled={info.not_scheduled}")
                else:
                    r = obj.get("row", {})
                    print(f"    - {r.get('code','')} | {r.get('name','')} | kls {r.get('class','')} | "
                          f"{r.get('sks','')} SKS | id={r.get('id_mk_smt','')}")
    print("\n## detail cursor contoh (tab 1 baris pertama selectable):")
    app.tab = 0
    app.rebuild()
    app.cursor[0] = next((i for i, r in enumerate(app.rows) if r[0] == "class"), 0)
    for text, _ in app._detail_lines():
        print(" ", text)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_plan_targets(path: str | None) -> list[Target]:
    """Baca file target spoiler (format irs_targets.json / daftar string)."""
    if not path:
        return []
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"gagal baca plan {path}: {exc}")
    items = cfg.get("targets", []) if isinstance(cfg, dict) else cfg
    out: list[Target] = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            tgt = parse_cli_target(it)
            out.append(tgt)
            continue
        if not isinstance(it, dict):
            continue
        out.append(Target(
            makul_id=str(it.get("makul_id") or "").strip(),
            code=str(it.get("code") or "").strip().upper(),
            name=str(it.get("name") or "").strip(),
            class_pref=str(it.get("class") or it.get("kelas") or "").strip(),
            priority=to_int(it.get("priority"), 50 + i),
            allow_other_class=bool(it.get("allow_other_class", True)),
            lecturer_pref=[str(x) for x in (it.get("lecturers") or it.get("dosen") or [])],
            id_mk_smt=str(it.get("id_mk_smt") or it.get("id_kelas") or "").strip(),
        ))
    out = [t for t in out if t.makul_id or t.code or t.name or t.id_mk_smt]
    out.sort(key=lambda t: t.priority)
    return out


def collect_watch(args: argparse.Namespace) -> list[str]:
    ids: list[str] = []
    for chunk in (args.watch or []):
        for tok in re.split(r"[,\s]+", chunk):
            tok = tok.strip()
            if tok.isdigit() and tok not in ids:
                ids.append(tok)
    if args.targets:
        try:
            cfg = json.loads(Path(args.targets).read_text(encoding="utf-8"))
            items = cfg.get("targets", []) if isinstance(cfg, dict) else cfg
            for it in items:
                if isinstance(it, dict):
                    mid = str(it.get("makul_id") or "").strip()
                    if mid.isdigit() and mid not in ids:
                        ids.append(mid)
                elif isinstance(it, str):
                    head = it.split(":")[0].strip()
                    if head.isdigit() and head not in ids:
                        ids.append(head)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"gagal baca targets {args.targets}: {exc}")
    if getattr(args, "plan", None):
        for tgt in load_plan_targets(args.plan):
            if tgt.makul_id.isdigit() and tgt.makul_id not in ids:
                ids.append(tgt.makul_id)
    return ids


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="TUI war IRS SIAP UNDIP: pilih kelas dari terminal, submit langsung via AJAX.",
        epilog=(
            "Contoh:\n"
            "  export SIAP_COOKIE='sia_app_session=...; cookiesession1=...'\n"
            "  python3 siap_irs_tui.py\n"
            "  python3 siap_irs_tui.py --cookies-json state_siap.json --watch 56598,56602 --auto-sec 3\n"
            "  python3 siap_irs_tui.py --cookies-json state_siap.json --plan irs_targets.json --auto-sec 3 --auto-submit\n"
            "  python3 siap_irs_tui.py --cookies-json state_siap.json --snapshot\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--cookie", help="string cookie 'a=b; c=d'")
    p.add_argument("--cookies-file", help="file 'nama=nilai' per baris")
    p.add_argument("--cookies-json", help="storageState Playwright (cookies[])")
    p.add_argument("--watch", action="append", help="makul_id tambahan untuk diminta ke /list dan /table (mis. 56598,56602)")
    p.add_argument("--targets", help="file JSON seperti irs_targets.json (ambil makul_id-nya)")
    p.add_argument("--plan", help="file JSON target spoiler; kelas tersedia otomatis ditandai (makul_id ikut di-watch)")
    p.add_argument("--auto-submit", action="store_true", help="submit otomatis begitu semua target --plan siap")
    p.add_argument("--auto-sec", type=float, default=0.0, help="auto-refresh tiap N detik (0=off)")
    p.add_argument("--delay", type=float, default=0.0, help="jeda antar POST proses_irs (default 0)")
    p.add_argument("--snapshot", action="store_true", help="cetak dump state tanpa TUI lalu keluar")
    return p


def main() -> int:
    args = build_parser().parse_args()
    args.plan_targets = load_plan_targets(args.plan) if args.plan else []
    args.watch = collect_watch(args)
    cookies = load_cookies(args)
    client = SiapClient(cookies)
    app = App(args, client)
    if args.snapshot:
        try:
            snapshot(app)
        except SessionExpired as exc:
            print(f"sesi habis: {exc}")
            return 3
        except SiapError as exc:
            print(f"error: {exc}")
            return 1
        return 0
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())

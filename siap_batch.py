#!/usr/bin/env python3
"""siap_batch.py — batch assign IRS SIAP UNDIP tanpa TUI (headless).

Dipakai kalau mau saya/otomasi yang mendaftarkan semua kelas dari file plan:
fetch katalog -> tunggu target muncul & periode buka -> pilih kelas -> POST
/irs/mhs/irs/proses_irs berurutan tanpa reload tabel -> verifikasi /diambil.

Contoh:
  # lihat kandidat tanpa submit
  python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \\
      --plan irs_targets.json --dry-run

  # eksekusi sekali jalan saat katalog sudah siap
  python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \\
      --plan irs_targets.json --execute

  # mode war: poll tiap 2 detik sampai target muncul dan periode dibuka
  python3 siap_batch.py --cookies-file /tmp/opencode/siapcheck/cookie_line.txt \\
      --plan irs_targets.json --execute --wait --poll 2 --max-wait 7200

  # daftarkan semua kelas yang sedang tersedia (pilih terbaik per mata kuliah)
  python3 siap_batch.py --cookies-file ... --all-available --execute
"""

from __future__ import annotations

import argparse
import random
import re
import time
from pathlib import Path
from typing import Any

from siap_irs_tui import ClassItem, item_from_card, load_plan_targets, parse_courses
from siap_irs_war import (
    SiapClient,
    SiapError,
    SessionExpired,
    Target,
    load_cookies,
    parse_diambil,
    parse_table_cards,
    to_int,
)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def wait_seconds(poll: float, err_streak: int = 0) -> float:
    """Jitter + backoff eksponensial saat server error (maks 60 detik)."""
    base = max(0.2, poll)
    if err_streak:
        base = min(base * (2 ** min(err_streak, 4)), 60.0)
    return base * random.uniform(0.85, 1.15)


# ---------------------------------------------------------------------------
# Fetch & pilih
# ---------------------------------------------------------------------------

def collect_watch(args: argparse.Namespace, plan: list[Target]) -> list[str]:
    ids: list[str] = []
    for chunk in args.watch or []:
        for tok in re.split(r"[,\s]+", chunk):
            tok = tok.strip()
            if tok.isdigit() and tok not in ids:
                ids.append(tok)
    for t in plan:
        if t.makul_id.isdigit() and t.makul_id not in ids:
            ids.append(t.makul_id)
    return ids


def fetch_state(client: SiapClient, watch: list[str], page: str | None = None) -> dict[str, Any]:
    if page is None:
        page = client.page_irs()
    closed = "Tidak dalam periode" in page

    courses = parse_courses(client.list_catalog())
    if watch:
        courses.update({**courses, **parse_courses(client.list_catalog(watch, watch))})

    cards: dict[str, ClassItem] = {}
    for c in parse_table_cards(client.table()):
        it = item_from_card(c)
        cards[it.id_mk_smt] = it
    if watch:
        for c in parse_table_cards(client.table(watch, watch)):
            it = item_from_card(c)
            cards[it.id_mk_smt] = it

    di = client.diambil()
    total_sks = int(di.get("total_sks", 0) or 0)
    rows = parse_diambil(di.get("html", ""))
    return {
        "closed": closed,
        "courses": courses,
        "cards": list(cards.values()),
        "total_sks": total_sks,
        "diambil": rows,
    }


def _rank(adds: list[ClassItem], pref: str) -> list[ClassItem]:
    pool = adds
    pref = (pref or "").strip().upper()
    if pref:
        exact = [c for c in adds if c.klass.upper() == pref]
        if exact:
            pool = exact
    return sorted(
        pool,
        key=lambda c: (0 if (c.quota and c.free > 0) else 1, -c.free, c.klass or "Z"),
    )


def pick_for_target(tgt: Target, cards: list[ClassItem]) -> tuple[str, ClassItem | None, list[ClassItem]]:
    """Kembalikan (status, pilihan, kandidat_terurut): selected | ready | waiting."""
    matched = [c for c in cards if tgt.matches(c)]
    selected = [c for c in matched if c.action != "add"]
    if selected:
        return "selected", selected[0], []
    adds = [c for c in matched if c.action == "add"]
    if not adds:
        return "waiting", None, []
    pref = (tgt.class_pref or "").strip().upper()
    if pref:
        exact = [c for c in adds if c.klass.upper() == pref]
        if exact:
            if tgt.allow_other_class:
                rest = [c for c in adds if c.klass.upper() != pref]
                ranked = _rank(exact, "") + _rank(rest, "")
            else:
                ranked = _rank(exact, "")
            return "ready", ranked[0], ranked
        if not tgt.allow_other_class:
            return "waiting", None, []
    ranked = _rank(adds, "")
    return "ready", ranked[0], ranked


def all_available_targets(cards: list[ClassItem]) -> tuple[list[Target], dict[str, list[ClassItem]]]:
    groups: dict[str, list[ClassItem]] = {}
    for c in cards:
        if c.action == "add":
            groups.setdefault(c.makul_id, []).append(c)
    targets = [Target(makul_id=mid) for mid in sorted(groups)]
    return targets, groups


def describe(tgt: Target, status: str, chosen: ClassItem | None) -> str:
    if status == "selected":
        c = chosen
        extra = f" kelas {c.klass} id={c.id_mk_smt}" if c else ""
        return f"SUDAH TERPILIH {tgt.label()}{extra}"
    if status == "ready" and chosen:
        free = f"sisa {chosen.free}/{chosen.quota}" if chosen.quota else "kuota ?"
        return (f"SIAP {tgt.label()} -> {chosen.code or chosen.name} kelas {chosen.klass} "
                f"id={chosen.id_mk_smt} ({chosen.day} {chosen.start[:5]}-{chosen.end[:5]}, {free})")
    return f"MENUNGGU {tgt.label()} (kelas belum muncul/terjadwal)"


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

def run(args: argparse.Namespace) -> int:
    plan = args.plan_targets
    if not plan and not args.all_available:
        log("isi --plan FILE atau --all-available")
        return 1
    watch = collect_watch(args, plan)
    cookies = load_cookies(args)
    client = SiapClient(cookies)

    deadline = time.time() + max(0.0, args.max_wait)
    done: set[int] = set()
    failed: dict[int, set[str]] = {}
    attempts: dict[int, int] = {}
    last_sig: Any = None
    last_note = 0.0
    submitted_once = False

    if args.dry_run:
        try:
            st = fetch_state(client, watch)
        except SessionExpired as exc:
            log(f"SESI HABIS: {exc}")
            return 3
        except SiapError as exc:
            log(f"fetch error: {exc}")
            return 1
        cards = st["cards"]
        log(f"kartu {len(cards)} | tersedia {sum(1 for c in cards if c.action == 'add')} | "
            f"SKS {st['total_sks']} | MK {len(st['diambil'])} | "
            f"periode {'TUTUP' if st['closed'] else 'BUKA'}")
        if plan:
            targets = plan
        else:
            targets, _ = all_available_targets(cards)
        print()
        for i, t in enumerate(targets, 1):
            status, chosen, ranked = pick_for_target(t, cards)
            print(f"[{i}/{len(targets)}] {describe(t, status, chosen)}")
            if status == "ready" and ranked and len(ranked) > 1:
                for alt in ranked[1:4]:
                    free = f"sisa {alt.free}/{alt.quota}" if alt.quota else "kuota ?"
                    print(f"    alt: {alt.code or alt.name} kelas {alt.klass} id={alt.id_mk_smt} "
                          f"{alt.day} {alt.start[:5]}-{alt.end[:5]} {free}")
        if args.dump_json:
            import json
            out = []
            for t in targets:
                status, chosen, ranked = pick_for_target(t, cards)
                out.append({
                    "target": t.label(),
                    "makul_id": t.makul_id,
                    "status": status,
                    "chosen": chosen.__dict__ if chosen else None,
                    "candidates": [c.__dict__ for c in ranked],
                })
            Path(args.dump_json).write_text(json.dumps(out, indent=2), encoding="utf-8")
            log(f"dump -> {args.dump_json}")
        return 0

    if not args.execute:
        log("pakai --dry-run untuk preview atau --execute untuk submit.")
        return 1

    err_streak = 0
    while True:
        try:
            page = client.page_irs()
            closed = "Tidak dalam periode" in page
            # Mode hemat: selama periode TUTUP + --wait, cukup GET halaman IRS
            # (1 request ~250 KB) tanpa /list + /table (650 KB) + /diambil.
            # /list, /table, /diambil baru diambil setelah notice periode hilang.
            if args.wait and not args.no_period_gate and closed:
                if last_sig != "minimal":
                    log("periode IRS TUTUP — mode hemat: hanya cek halaman sampai periode dibuka ...")
                    last_sig = "minimal"
                    last_note = time.time()
                if time.time() >= deadline:
                    log(f"timeout menunggu periode IRS dibuka ({args.max_wait:g}s).")
                    return 2
                now = time.time()
                if now - last_note >= 30:
                    log("masih TUTUP; menunggu periode IRS dibuka ...")
                    last_note = now
                time.sleep(wait_seconds(max(args.poll, getattr(args, "gate_poll", 5.0))))
                continue
            st = fetch_state(client, watch, page=page)
            err_streak = 0
        except SessionExpired as exc:
            log(f"SESI HABIS: {exc}")
            return 3
        except SiapError as exc:
            err_streak += 1
            if not args.wait:
                log(f"fetch error: {exc}")
                return 1
            delay = wait_seconds(args.poll, err_streak)
            log(f"fetch error ({err_streak}x): {exc} | retry {delay:.1f}s")
            time.sleep(delay)
            continue

        cards = st["cards"]
        add_n = sum(1 for c in cards if c.action == "add")
        targets = plan if plan else all_available_targets(cards)[0]
        # Mode all-available: target yang sudah tidak punya kartu add dianggap selesai
        # dan tidak perlu dilacak; loop berhenti saat tidak ada add tersisa.
        if not plan and not targets:
            log(f"SELESAI: tidak ada kelas tersisa untuk didaftarkan "
                f"(SKS {st['total_sks']}, MK {len(st['diambil'])})")
            return 0

        statuses: list[tuple[str, ClassItem | None, list[ClassItem]]] = []
        for idx, t in enumerate(targets):
            if plan and idx in done:
                statuses.append(("selected", None, []))
                continue
            statuses.append(pick_for_target(t, cards))
        if plan:
            for idx, (status, chosen, _ranked) in enumerate(statuses):
                if status == "selected" and chosen:
                    if idx not in done:
                        done.add(idx)
                        log(f"[{idx + 1}/{len(targets)}] sudah terpilih: {describe(targets[idx], status, chosen)}")

        sig = (st["closed"], add_n, st["total_sks"], len(st["diambil"]),
               len(done) if plan else 0, len(targets))
        if sig != last_sig:
            log(f"kartu {len(cards)} | tersedia {add_n} | SKS {st['total_sks']} | "
                f"MK {len(st['diambil'])} | periode {'TUTUP' if st['closed'] else 'BUKA'}"
                + (f" | target selesai {len(done)}/{len(targets)}" if plan else f" | mk tersedia {len(targets)}"))
            last_sig = sig

        if plan and all(i in done for i in range(len(targets))):
            log(f"SELESAI: semua target terdaftar ({len(done)}/{len(targets)}), "
                f"SKS {st['total_sks']}, MK {len(st['diambil'])}")
            return 0

        gate_ok = (not st["closed"]) or args.no_period_gate

        # Kumpulkan kandidat submit.
        ready: list[tuple[int, Target, ClassItem]] = []
        waiting_any = False
        for idx, (status, chosen, ranked) in enumerate(statuses):
            if plan and idx in done:
                continue
            if status == "waiting":
                waiting_any = True
                continue
            if status != "ready" or not chosen:
                continue
            # key stabil: index untuk plan, makul_id untuk all-available (idx bergeser tiap fetch)
            key_idx = idx if plan else hash_key(targets[idx].makul_id)
            fails = failed.setdefault(key_idx, set())
            pool = [c for c in ranked if c.id_mk_smt not in fails]
            if not pool and attempts.get(key_idx, 0) < args.attempts:
                failed[key_idx] = set()
                pool = ranked
            if pool and attempts.get(key_idx, 0) < args.attempts:
                ready.append((idx, targets[idx], pool[0]))

        if args.wait_all and waiting_any:
            ready = []

        if gate_ok and ready:
            submitted_once = True
            for idx, tgt, chosen in ready:
                if plan:
                    key_idx = idx
                else:
                    key_idx = hash_key(tgt.makul_id)
                if attempts.get(key_idx, 0) >= args.attempts:
                    continue
                attempts[key_idx] = attempts.get(key_idx, 0) + 1
                log(f"submit {tgt.label()} -> {chosen.code or chosen.name} kelas {chosen.klass} "
                    f"id={chosen.id_mk_smt} (sisa {chosen.free}/{chosen.quota})")
                t0 = time.perf_counter()
                try:
                    resp = client.proses_irs(chosen.id_mk_smt)
                except SessionExpired as exc:
                    log(f"SESI HABIS: {exc}")
                    return 3
                except SiapError as exc:
                    log(f"  ERROR: {exc}")
                    failed.setdefault(key_idx, set()).add(chosen.id_mk_smt)
                    continue
                ms = (time.perf_counter() - t0) * 1000.0
                status = resp.get("status")
                text = str(resp.get("text", "")).strip()
                if status == 1:
                    if plan:
                        done.add(idx)
                    log(f"  OK ({ms:.0f}ms): {text or 'status=1'}")
                else:
                    failed.setdefault(key_idx, set()).add(chosen.id_mk_smt)
                    log(f"  DITOLAK ({ms:.0f}ms, status={status}): {text or '-'}")
                if args.delay:
                    time.sleep(args.delay)

            # Verifikasi cepat via /diambil (tanpa reload tabel 650 KB).
            try:
                di = client.diambil()
                total = int(di.get("total_sks", 0) or 0)
                rows = parse_diambil(di.get("html", ""))
                log(f"verifikasi: total_sks={total}, {len(rows)} MK")
            except SiapError as exc:
                log(f"verifikasi gagal: {exc}")
            continue

        # Tidak ada yang disubmit di putaran ini: cek kondisi selesai / tunggu.
        if not plan:
            # all-available: kalau tidak ada ready dan add masih ada, kemungkinan
            # semua kandidat sudah gagal; cek attempts.
            if not waiting_any and not ready:
                exhausted = all(
                    attempts.get(hash_key(t.makul_id), 0) >= args.attempts for t in targets
                )
                if exhausted and not args.wait:
                    log("semua kandidat kelas gagal/ditolak.")
                    return 1
        else:
            unresolved = [i for i in range(len(targets)) if i not in done]
            if unresolved and not waiting_any and not ready:
                exhausted = all(attempts.get(i, 0) >= args.attempts for i in unresolved)
                if exhausted:
                    log(f"berhenti: {len(done)}/{len(targets)} target selesai; "
                        f"sisanya gagal setelah {args.attempts} percobaan.")
                    return 1

        if not args.wait:
            if not gate_ok:
                log("periode IRS masih TUTUP di halaman; tidak ada submit (pakai --wait atau --no-period-gate).")
                return 2
            if plan:
                rem = len(targets) - len(done)
                log(f"tidak ada kandidat siap; target belum selesai: {rem}/{len(targets)}")
            else:
                log("tidak ada kandidat siap.")
            return 2

        if time.time() >= deadline:
            log(f"timeout menunggu katalog ({args.max_wait:g}s); "
                + (f"selesai {len(done)}/{len(targets)}" if plan else f"{len(targets)} mk menunggu"))
            return 2

        now = time.time()
        if now - last_note >= 5:
            if not gate_ok:
                log("menunggu periode IRS dibuka (notice 'Tidak dalam periode' masih ada) ...")
            elif waiting_any:
                log("menunggu kelas target muncul di katalog ...")
            else:
                log("menunggu kandidat kelas berikutnya ...")
            last_note = now
        time.sleep(wait_seconds(args.poll))


def hash_key(mid: str) -> int:
    """Key stabil untuk mode all-available (berbasis makul_id, bukan index)."""
    # dipetakan ke integer negatif supaya tidak bentrok dengan index plan
    h = 0
    for ch in mid:
        h = (h * 131 + ord(ch)) % 1000003
    return -(h + 1)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Batch assign IRS SIAP UNDIP tanpa TUI: tunggu katalog, pilih, submit semua.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Contoh:\n"
            "  python3 siap_batch.py --cookies-file cookie_line.txt --plan irs_targets.json --dry-run\n"
            "  python3 siap_batch.py --cookies-file cookie_line.txt --plan irs_targets.json --execute --wait --poll 3\n"
            "  python3 siap_batch.py --cookies-file cookie_line.txt --all-available --execute\n\n"
            "Saat --wait: selama periode TUTUP hanya halaman /irs yang dicek (mode hemat);\n"
            "error beruntun di-retry dengan backoff eksponensial + jitter.\n"
        ),
    )
    p.add_argument("--cookie", help="string cookie 'a=b; c=d'")
    p.add_argument("--cookies-file", help="file 'nama=nilai' per baris")
    p.add_argument("--cookies-json", help="storageState Playwright (cookies[])")
    p.add_argument("--plan", help="file JSON target (format irs_targets.json; dukung makul_id/code/name/id_mk_smt/class)")
    p.add_argument("--all-available", action="store_true",
                   help="tanpa plan: daftarkan semua kelas yang tersedia, pilih terbaik per mata kuliah")
    p.add_argument("--watch", action="append", help="makul_id tambahan untuk diminta ke /list dan /table")
    p.add_argument("--execute", action="store_true", help="benar-benar POST proses_irs")
    p.add_argument("--dry-run", action="store_true", help="tampilkan kandidat tanpa submit")
    p.add_argument("--dump-json", help="(dry-run) simpan hasil pilihan ke JSON")
    p.add_argument("--wait", action="store_true", help="poll sampai target muncul dan periode dibuka")
    p.add_argument("--poll", type=float, default=2.0, help="interval polling katalog detik + jitter (default 2)")
    p.add_argument("--gate-poll", type=float, default=5.0,
                   help="interval polling halaman saat periode masih TUTUP, mode hemat (default 5)")
    p.add_argument("--max-wait", type=float, default=3600.0, help="batas waktu menunggu detik (default 3600)")
    p.add_argument("--attempts", type=int, default=8, help="maks percobaan submit per target (default 8)")
    p.add_argument("--delay", type=float, default=0.0, help="jeda antar POST proses_irs (default 0)")
    p.add_argument("--no-period-gate", action="store_true",
                   help="jangan tunggu notice 'Tidak dalam periode' hilang")
    p.add_argument("--wait-all", action="store_true",
                   help="tunggu semua target punya kelas dulu baru submit batch sekaligus")
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.dry_run and args.execute:
        raise SystemExit("pilih salah satu: --dry-run atau --execute")
    args.plan_targets = load_plan_targets(args.plan) if args.plan else []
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

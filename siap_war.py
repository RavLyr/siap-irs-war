#!/usr/bin/env python3
"""siap_war.py — login SSO interaktif lalu langsung masuk TUI war IRS SIAP UNDIP.

Alur:
  1. Tanya Email SSO + Password (password tidak ditampilkan).
  2. Jalankan siap_cookie.js (Playwright): SSO -> Microsoft OAuth -> cookie SIAP.
  3. exec siap_irs_tui.py dengan cookie segar; --plan menandai target spoiler,
     --auto-submit mengirim semua sekaligus begitu semua target siap.

Contoh:
  python3 siap_war.py
  python3 siap_war.py --plan irs_targets.json --auto-sec 3 --auto-submit
  python3 siap_war.py --skip-login --plan irs_targets.json --auto-sec 3
"""

from __future__ import annotations

import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_STATE = "/tmp/opencode/siapcheck/state_siap.json"
DEFAULT_COOKIE = "/tmp/opencode/siapcheck/cookie_line.txt"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Login SSO dulu (email+password), lalu buka TUI war IRS SIAP.",
        epilog=(
            "Contoh:\n"
            "  python3 siap_war.py --plan irs_targets.json --auto-sec 3 --auto-submit\n"
            "  python3 siap_war.py --skip-login --watch 56598,56602\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--email", help="prefill email SSO (kalau tidak ada, ditanya)")
    p.add_argument("--skip-login", action="store_true",
                   help="jangan tanya kredensial; pakai cookie/state yang sudah ada")
    p.add_argument("--headed", action="store_true", help="tampilkan jendela Chromium saat login")
    p.add_argument("--state", default=DEFAULT_STATE, help="path storageState Playwright")
    p.add_argument("--cookie-file", default=DEFAULT_COOKIE, help="path simpan baris cookie SIAP")

    # Passthrough ke siap_irs_tui.py
    p.add_argument("--watch", action="append", help="makul_id tambahan untuk /list dan /table")
    p.add_argument("--targets", help="file JSON target (format irs_targets.json)")
    p.add_argument("--plan", help="file JSON target spoiler; kelas yang muncul ditandai otomatis")
    p.add_argument("--auto-sec", type=float, default=0.0, help="auto-refresh katalog tiap N detik")
    p.add_argument("--auto-submit", action="store_true",
                   help="submit otomatis begitu semua target --plan siap")
    p.add_argument("--delay", type=float, default=0.0, help="jeda antar POST proses_irs")
    p.add_argument("--snapshot", action="store_true", help="dump state tanpa TUI")
    return p


def do_login(args: argparse.Namespace) -> bool:
    node = "node"
    email = args.email or ""
    for attempt in range(1, 4):
        if attempt == 1 and email:
            shown = email
        else:
            try:
                shown = input("Email SSO UNDIP: ").strip()
            except EOFError:
                print()
                return False
        if not shown:
            print("Email kosong.")
            continue
        try:
            password = getpass.getpass("Password SSO (tidak ditampilkan): ")
        except EOFError:
            print()
            return False
        if not password:
            print("Password kosong.")
            continue

        env = os.environ.copy()
        env["SSO_EMAIL"] = shown
        env["SSO_PASSWORD"] = password
        cmd = [
            node, str(ROOT / "siap_cookie.js"),
            "--out", args.state,
            "--cookie-file", args.cookie_file,
        ]
        if args.headed:
            cmd.append("--headed")
        print(f"Login SSO sebagai {shown} → Microsoft OAuth ...", flush=True)
        try:
            rc = subprocess.run(cmd, env=env, cwd=str(ROOT)).returncode
        except FileNotFoundError:
            print("node tidak ditemukan di PATH.")
            return False
        if rc == 0:
            print("Login sukses; cookie SIAP segar tersimpan.")
            return True
        print(f"Login gagal (rc={rc}); percobaan {attempt}/3.")
    return False


def main() -> int:
    args = build_parser().parse_args()
    state = Path(args.state)
    cookie = Path(args.cookie_file)

    if not args.skip_login:
        if not do_login(args):
            print("Login tidak berhasil; TUI tidak dibuka.")
            return 1

    if cookie.exists():
        tui_cookie_args = ["--cookies-file", str(cookie)]
    elif state.exists():
        tui_cookie_args = ["--cookies-json", str(state)]
    else:
        print("Cookie/state SIAP belum ada; jalankan tanpa --skip-login untuk login dulu.")
        return 1

    cmd = [sys.executable, str(ROOT / "siap_irs_tui.py")] + tui_cookie_args
    for w in args.watch or []:
        cmd += ["--watch", w]
    if args.targets:
        cmd += ["--targets", args.targets]
    if args.plan:
        cmd += ["--plan", args.plan]
    if args.auto_sec:
        cmd += ["--auto-sec", str(args.auto_sec)]
    if args.auto_submit:
        cmd += ["--auto-submit"]
    if args.delay:
        cmd += ["--delay", str(args.delay)]
    if args.snapshot:
        cmd += ["--snapshot"]

    env = os.environ.copy()
    env.pop("SIAP_COOKIE", None)  # biar file cookie segar yang dipakai
    os.execvpe(sys.executable, cmd, env)


if __name__ == "__main__":
    raise SystemExit(main())

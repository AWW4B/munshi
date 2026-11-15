"""Run the cloud service or create the first Systoso staff account.

    python -m munshi_cloud serve
    python -m munshi_cloud create-staff --username ops   (password read from MUNSHI_STAFF_PASSWORD or prompted)
    python -m munshi_cloud check-config                  (what is configured; verifies each configured provider's credentials)
    python -m munshi_cloud eval [--mode offline|live]    (measure the assistant against the evaluation cases)
    python -m munshi_cloud bench                         (measure latency and overheads)
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from aiohttp import web

from .app import Settings, configure_logging, create_app
from .envfile import load_env_file
from .security import MIN_PASSWORD_LENGTH, hash_password
from .store import Store


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    parser = argparse.ArgumentParser(prog="munshi-cloud")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("check-config")
    ev = sub.add_parser("eval")
    ev.add_argument("--mode", choices=["offline", "live"], default="offline")
    ev.add_argument("--category")
    ev.add_argument("--out")
    sub.add_parser("bench")
    dev = sub.add_parser("create-developer")
    dev.add_argument("--username", required=True)
    dev.add_argument("--role", choices=["dev_viewer", "dev_analyst", "dev_admin"], default="dev_admin")
    staff = sub.add_parser("create-staff")
    staff.add_argument("--username", required=True)
    args = parser.parse_args(argv)
    settings = Settings.from_env()

    if args.command == "check-config":
        from .checkconfig import run

        return run()
    if args.command == "eval":
        from .evals.runner import main as run_eval

        return run_eval(["--mode", args.mode] + (["--category", args.category] if args.category else []) + (["--out", args.out] if args.out else []))
    if args.command == "bench":
        from .evals.bench import main as run_bench

        return run_bench()

    if args.command == "create-developer":
        from .devportal.auth import DevAuth

        password = os.environ.get("MUNSHI_DEV_PASSWORD") or getpass.getpass(f"Password (min {MIN_PASSWORD_LENGTH} chars): ")
        try:
            user = DevAuth(Store(settings.db_path)).create_user(args.username, password, args.role)
        except ValueError as exc:
            sys.exit(str(exc))
        print(f"Created developer {user['username']} ({user['role']}).")
        return 0

    if args.command == "create-staff":
        password = os.environ.get("MUNSHI_STAFF_PASSWORD") or getpass.getpass(f"Password (min {MIN_PASSWORD_LENGTH} chars): ")
        if len(password) < MIN_PASSWORD_LENGTH:
            sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        store = Store(settings.db_path)
        if store.user_by_username(args.username):
            sys.exit("That username already exists.")
        store.create_user(None, args.username, hash_password(password), "staff")
        print(f"Created staff user {args.username}.")
        return 0

    configure_logging()
    web.run_app(create_app(settings), host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())

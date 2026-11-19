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
import time

from aiohttp import web

from .app import Settings, configure_logging, create_app
from .envfile import load_env_file
from .secrets import SecretsError, load_secrets, refuse_dotenv_outside_development
from .security import MIN_PASSWORD_LENGTH, hash_password
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="munshi-cloud")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve")
    sub.add_parser("check-config")
    setup = sub.add_parser("setup", help="prepare a database and a configuration file (safe to run again)")
    setup.add_argument("--database-url", default=os.environ.get("MUNSHI_DATABASE_URL", ""), help="postgresql://user:password@host:5432/dbname (default: a local SQLite file)")
    setup.add_argument("--sqlite-path", default=os.environ.get("MUNSHI_DB_PATH", "munshi-cloud.sqlite"))
    setup.add_argument("--create-database", action="store_true", help="create the PostgreSQL database if it does not exist")
    setup.add_argument("--admin-username", default="admin")
    setup.add_argument("--env-file", default="", help="default: .env for development, munshi.env otherwise (a .env file is refused outside development)")
    setup.add_argument("--environment", choices=["development", "staging", "production"], default="development")
    setup.add_argument("--redis-url", default=os.environ.get("MUNSHI_REDIS_URL", ""))
    sub.add_parser("doctor", help="check the database, migrations, Redis and configuration")
    dbs = sub.add_parser("db-setup", help="Oracle only: create the schema owner, the application user, the tables and the grants (safe to run again)")
    dbs.add_argument("--target", choices=["core", "logs"], required=True)
    dbs.add_argument("--schema-owner", default="", help="default: MUNSHI_CORE or MUNSHI_LOGS")
    dbm = sub.add_parser("db-migrate", help="Oracle only: apply any DDL file newer than the version this database records")
    dbm.add_argument("--target", choices=["core", "logs"], required=True)
    dbm.add_argument("--schema-owner", default="")
    purge = sub.add_parser("logs-purge", help="delete rows from the Logs database that are past their retention period")
    purge.add_argument("--dry-run", action="store_true", help="print what would be deleted and from where, and delete nothing")
    mig = sub.add_parser("migrate-to-postgres", help="copy an existing SQLite deployment into an empty PostgreSQL database")
    mig.add_argument("--from", dest="source", required=True, help="the SQLite file")
    mig.add_argument("--to", dest="target", required=True, help="postgresql://... (an empty database)")
    mig.add_argument("--skip", action="append", default=[], help="a table not to copy (repeatable)")
    mig.add_argument("--dry-run", action="store_true")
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
    adm = sub.add_parser("create-admin", help="create the first admin account")
    adm.add_argument("--username", required=True)
    args = parser.parse_args(argv)
    try:   # secrets first: everything below reads configuration from the environment
        refuse_dotenv_outside_development()
        load_env_file()         # development only: see envfile.py
        load_secrets()
    except SecretsError as exc:
        sys.exit(str(exc))
    settings = Settings.from_env()

    if args.command == "setup":
        from .setup import SetupOptions, run_setup

        result = run_setup(SetupOptions(database_url=args.database_url, sqlite_path=args.sqlite_path, create_database=args.create_database, admin_username=args.admin_username,
                                        env_file=args.env_file or (".env" if args.environment == "development" else "munshi.env"), environment=args.environment, redis_url=args.redis_url))
        for step in result.steps:
            print(f"[{'ok' if step.ok else 'FAILED'}] {step.name}: {step.detail}")
        if result.generated_password:
            print()
            print(f"Operator password (shown once, store it in a password manager): {result.generated_password}")
        if result.ok:
            print()
            print("Next: python -m munshi_cloud serve   (then open /admin/ for operators and /app/ for shops)")
        return 0 if result.ok else 1
    if args.command == "migrate-to-postgres":
        from .tools.migrate_pg import migrate

        report = migrate(args.source, args.target, skip=set(args.skip), dry_run=args.dry_run)
        for t in report.tables:
            print(f"[{'ok' if t.verified else 'MISMATCH'}] {t.table}: {t.copied}/{t.source_rows} rows {t.note}".rstrip())
        for problem in report.problems:
            print(f"[FAILED] {problem}")
        print("Done: every table matches." if report.ok else "Not complete: see above. The source was not changed.")
        return 0 if report.ok else 1
    if args.command in {"db-setup", "db-migrate"}:
        from .db.oracle_setup import SetupError, run_migrate, run_setup

        action = run_setup if args.command == "db-setup" else run_migrate
        try:
            steps = action(args.target, owner=args.schema_owner or None)
        except SetupError as exc:
            sys.exit(str(exc))
        for step in steps:
            print(f"[{'ok' if step.ok else 'FAILED'}] {step.name}: {step.detail}")
        if all(s.ok for s in steps) and args.command == "db-setup":
            print()
            print(f"Next: python -m munshi_cloud db-setup --target {'logs' if args.target == 'core' else 'core'}, then python -m munshi_cloud doctor")
        return 0 if all(s.ok for s in steps) else 1
    if args.command == "logs-purge":
        from . import logretention
        from .aiconfig import load_ai_config
        from .db import open_logs_database
        from .logstore import LogStore

        keep_days = load_ai_config().privacy.retention_days
        days = logretention.periods(privacy_retention_days=keep_days)
        print("Retention: " + ", ".join(f"{group} {value} days" if value else f"{group} never purged" for group, value in days.items()))
        logs_db = open_logs_database()
        store = LogStore(logs_db) if logs_db is not None else Store(settings.db_path)
        try:
            if args.dry_run:
                for rule, statement, params in logretention.plan(privacy_retention_days=keep_days):
                    print(f"  would run: {statement}" + (f"   [cutoff {time.strftime('%Y-%m-%d', time.localtime(params[0]))}]" if params else ""))
                return 0
            removed = logretention.purge(store, privacy_retention_days=keep_days)
            for table, count in removed.items():
                print(f"[{'ok' if count >= 0 else 'FAILED':>6}] {table}: " + (f"{count} rows removed" if count >= 0 else "could not be purged; see the log"))
            return 1 if any(c < 0 for c in removed.values()) else 0
        finally:
            store.close()
    if args.command == "doctor":
        from .setup import run_doctor

        steps = run_doctor()
        for step in steps:
            print(f"[{'ok' if step.ok else 'PROBLEM'}] {step.name}: {step.detail}")
        return 0 if all(s.ok for s in steps) else 1
    if args.command == "check-config":
        from .checkconfig import run

        return run()
    if args.command == "eval":
        from .evals.runner import main as run_eval

        return run_eval(["--mode", args.mode] + (["--category", args.category] if args.category else []) + (["--out", args.out] if args.out else []))
    if args.command == "bench":
        from .evals.bench import main as run_bench

        return run_bench()

    if args.command in {"create-admin", "create-staff", "create-developer"}:
        from .db import oracle_configured, database_url
        if settings.role == "cloud" and os.environ.get("MUNSHI_ENV", "development").lower() != "development":
            if not oracle_configured() and not database_url():
                sys.exit(
                    "The shared cloud server will not run on a local SQLite file. Set MUNSHI_DB_ENGINE=oracle "
                    "or MUNSHI_DATABASE_URL."
                )

    if args.command == "create-admin":
        from .db import oracle_configured
        if oracle_configured():
            from .db.oracle import check_not_admin, oracle_settings
            try:
                check_not_admin(oracle_settings("core")["user"])
            except Exception as exc:
                sys.exit(str(exc))
        password = getpass.getpass(f"Admin password (min {MIN_PASSWORD_LENGTH} chars): ")
        if len(password) < MIN_PASSWORD_LENGTH:
            sys.exit(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        store = Store(settings.db_path)
        if store.user_by_username(args.username):
            sys.exit("That username already exists.")
        store.create_user(None, args.username, hash_password(password), "admin")
        print(f"Created admin user {args.username}.")
        return 0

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

    from .production import StartupRefused, enforce

    try:
        checks = enforce()
    except StartupRefused as exc:
        sys.exit(f"Refusing to start: {exc}")
    configure_logging()
    import logging

    for check in checks:
        logging.getLogger("munshi").info("start-up check: %s", check)
    web.run_app(create_app(settings), host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())

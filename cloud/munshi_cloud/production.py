"""Start-up refusals for anything that is not development.

A production server that quietly falls back to a local SQLite file, or connects as ADMIN, is worse than one that will not
start: the first loses the shop's accounts into a file nobody backs up, and the second hands every table to the request path.
So the checks below run before the application is built, and each one fails with a sentence saying exactly what to change.

Nothing here opens a wallet, reads a password or prints a value: it checks that names are set and that files exist.
"""

from __future__ import annotations

import os
from pathlib import Path

from .db import oracle_configured, database_url
from .secrets import ENVIRONMENTS


class StartupRefused(RuntimeError):
    """Raised instead of starting. The message is shown to the operator and names the setting to fix."""


def enforce(env=None, cwd: str | os.PathLike | None = None) -> list[str]:
    """Run every production check. Returns the list of checks that passed, for the start-up log."""
    env = os.environ if env is None else env
    mode = (env.get("MUNSHI_ENV") or "development").strip().lower()
    if mode not in ENVIRONMENTS:
        raise StartupRefused(f"MUNSHI_ENV must be one of {', '.join(ENVIRONMENTS)} (got {mode!r}).")
    if mode == "development":
        return ["development mode: production checks skipped"]

    passed = []
    if (Path(cwd or Path.cwd()) / ".env").exists():
        raise StartupRefused(
            f"A .env file is sitting next to the application while MUNSHI_ENV is {mode}. Secrets belong in "
            "/etc/munshi/munshi.env, which only root can read. Delete the .env file."
        )
    passed.append("no .env file beside the application")

    role = (env.get("MUNSHI_ROLE") or "").strip().lower()
    if role not in {"cloud", "hub"}:
        raise StartupRefused("Set MUNSHI_ROLE to 'cloud' (the shared server) or 'hub' (a shop computer).")
    passed.append(f"role is {role}")

    if role == "cloud":
        if not oracle_configured(env) and not database_url(env=env):
            raise StartupRefused(
                "The shared cloud server will not run on a local SQLite file. Set MUNSHI_DB_ENGINE=oracle with the "
                "MUNSHI_ORACLE_CORE_* and MUNSHI_ORACLE_LOGS_* settings, or MUNSHI_DATABASE_URL for PostgreSQL."
            )
        passed.append("a shared database engine is configured")

    if oracle_configured(env):
        from .db.oracle import OracleConfigError, check_not_admin, check_wallet, oracle_settings

        for target in ("core", "logs"):
            try:
                settings = oracle_settings(target, env)
                check_not_admin(settings["user"])
            except OracleConfigError as exc:
                raise StartupRefused(str(exc)) from exc
            missing = check_wallet(settings["wallet_dir"])
            if missing:
                raise StartupRefused(f"The {target} wallet folder {settings['wallet_dir']} is missing: {', '.join(missing)}.")
            _refuse_world_readable(settings["wallet_dir"])
            passed.append(f"{target}: application user is not ADMIN and the wallet is present")

    return passed


def _refuse_world_readable(directory: Path) -> None:
    """On a POSIX host a wallet other accounts can read is a leaked database. Windows has no equivalent bit to check."""
    if os.name != "posix":
        return
    mode = directory.stat().st_mode
    if mode & 0o007:
        raise StartupRefused(f"The wallet folder {directory} is readable by other users. Run: chmod 750 {directory}")

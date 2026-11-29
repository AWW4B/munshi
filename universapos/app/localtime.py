"""A Shop PC keeps its records in the shop's own time, so "today" is the shop's today.

Older databases stored UTC; they are converted once, after a backup. To undo it:
``python -m app.localtime utc`` (with POS_DATA_DIR set and the app closed).
Sign-in sessions stay in UTC.
"""
import datetime as dt
import sqlite3
import sys
from pathlib import Path

MARKER = "time_basis"
COMMON = ("created_at", "updated_at", "archived_at")
EXTRA = {"schema_migrations": ("applied_at",), "shifts": ("opened_at", "closed_at"),
         "paired_devices": ("last_seen", "revoked_at"), "agents": ("last_seen",),
         "ext_connections": ("last_sync",)}  # held sales, orders, income and cash moves use created_at
_STAMP = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] [0-9][0-9]:[0-9][0-9]:[0-9][0-9]"


def convert(path, basis: str = "local", backup_dir=None) -> int:
    """Move stored times to ``basis`` ("local" or "utc"); a database already there is
    left alone. Returns the number of values changed."""
    conn = sqlite3.connect(str(path), timeout=30)
    try:
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite\\_%' ESCAPE '\\'")]
        if "settings" not in tables:
            return 0
        row = conn.execute("SELECT value FROM settings WHERE key=?", (MARKER,)).fetchone()
        if (row[0] if row else "utc") == basis:
            return 0
        if backup_dir and "sales" in tables and conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            _backup(conn, Path(backup_dir), basis)
        changed = 0
        with conn:  # all or nothing, together with the marker
            conn.execute("BEGIN IMMEDIATE")
            for table in tables:
                if table == "sessions":
                    continue
                columns = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
                for column in columns.intersection(COMMON + EXTRA.get(table, ())):
                    changed += conn.execute(
                        f'UPDATE "{table}" SET "{column}"=datetime("{column}", ?) WHERE "{column}" GLOB ?',
                        ("localtime" if basis == "local" else "utc", _STAMP)).rowcount
            conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (MARKER, basis))
        return changed
    finally:
        conn.close()


def _backup(conn, folder: Path, basis: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"backup-{dt.datetime.now():%Y%m%d-%H%M%S}-before-{basis}-time.db"
    copy = sqlite3.connect(str(folder / name))
    try:
        conn.backup(copy)
    finally:
        copy.close()
    with conn:
        conn.execute("INSERT INTO backups(filename, kind, note, created_at) VALUES(?,?,?,?)",
                     (name, "pre-time", "before dates changed to local time",
                      dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))


if __name__ == "__main__":
    if sys.argv[1:] not in (["utc"], ["local"]):
        sys.exit(__doc__)
    from .db import DB_PATH
    print("changed", convert(DB_PATH, sys.argv[1]), "values")

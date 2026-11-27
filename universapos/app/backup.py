"""Backups: file-copy snapshots of the SQLite database.

An automatic backup is taken before every schema change (Business Builder
operations). Owners can also create, restore and download manual backups.
"""
import shutil
import sqlite3
import datetime as dt

from .db import BACKUP_DIR, DB_PATH, DATA_DIR, shop_now, BACKEND, table_exists


def create_backup(conn, kind="manual", note="") -> str:
    """SQLite: copy the DB file safely (WAL checkpoint first). MySQL/Postgres:
    register a marker reminding to use the server's native dump tool, since
    file copies are not valid for server databases. Returns the filename."""
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    if BACKEND != "sqlite":
        filename = f"backup-{stamp}-{kind}.note"
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        (BACKUP_DIR / filename).write_text(
            f"UniversaPOS runs on {BACKEND}. Take backups with the server's "
            f"native tool ({'mysqldump' if BACKEND == 'mysql' else 'pg_dump'}). "
            f"Requested backup: kind={kind} note={note} at {shop_now()}\n")
        conn.execute(
            "INSERT INTO backups(filename, kind, note, created_at) "
            "VALUES(?,?,?,?)",
            (filename, kind, note or f"{BACKEND}: use native dump", shop_now()))
        return filename
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.OperationalError:
        pass
    filename = f"backup-{stamp}-{kind}.db"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(DB_PATH, BACKUP_DIR / filename)
    conn.execute(
        "INSERT INTO backups(filename, kind, note, created_at) VALUES(?,?,?,?)",
        (filename, kind, note, shop_now()),
    )
    return filename


def rolling_daily_backup(conn, keep=14):
    """One auto backup per day (keeps the last `keep`). Cheap insurance."""
    today = dt.date.today().strftime("%Y%m%d")
    name = f"backup-{today}-daily.db"
    exists = conn.execute(
        "SELECT 1 FROM backups WHERE filename=?", (name,)
    ).fetchone()
    if not exists:
        create_backup(conn, kind="daily", note="Automatic daily backup")
    rows = conn.execute(
        "SELECT id FROM backups WHERE kind='daily' ORDER BY id DESC"
    ).fetchall()
    for r in rows[keep:]:
        old = conn.execute(
            "SELECT filename FROM backups WHERE id=?", (r["id"],)
        ).fetchone()
        try:
            (BACKUP_DIR / old["filename"]).unlink(missing_ok=True)
        except OSError:
            pass
        conn.execute("DELETE FROM backups WHERE id=?", (r["id"],))


def restore_backup(filename: str):
    """SQLite: overwrite the DB file (pre-restore snapshot first), then the
    caller should restart the app. Refuses names with path separators."""
    if BACKEND != "sqlite":
        raise ValueError(
            f"File restore is only for the SQLite backend. On {BACKEND}, "
            "restore with the server's native tool.")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError("Invalid backup filename")
    src = BACKUP_DIR / filename
    if not src.exists():
        raise FileNotFoundError("Backup not found")
    # Safety: snapshot the current DB before overwriting it.
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    shutil.copy2(DB_PATH, BACKUP_DIR / f"backup-{stamp}-pre-restore.db")
    for suffix in ("-wal", "-shm"):
        (DATA_DIR / f"universapos.db{suffix}").unlink(missing_ok=True)
    shutil.copy2(src, DB_PATH)

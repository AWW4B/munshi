"""Platform backup and recovery primitives used by the HTTP routers.

SQLite snapshots use the online backup API (never a plain copy of a live DB).
Restores are validated and staged beside the live database, protected by an
advisory maintenance lock, and atomically renamed. Existing request
connections are not coordinated by this architecture, so callers must report
``restart_required=True`` after every successful restore.
"""
import datetime as dt
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import tempfile
import threading
import zipfile

if os.name == "nt":  # the Shop PC
    import msvcrt

    def _lock_file(handle, take):
        handle.seek(0)
        if not take:
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            return
        while True:  # LK_LOCK gives up after ~10 s; a restore may take longer
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                return
            except OSError:
                pass
else:
    import fcntl

    def _lock_file(handle, take):
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX if take else fcntl.LOCK_UN)

from .. import localtime
from ..db import BACKEND, BACKUP_DIR, DATA_DIR, DB_PATH, shop_now

MAX_PACKAGE_UPLOAD_BYTES = 256 * 1024 * 1024
MAX_PACKAGE_MEMBERS = 2048
MAX_PACKAGE_MEMBER_BYTES = 512 * 1024 * 1024
MAX_PACKAGE_EXPANDED_BYTES = 1024 * 1024 * 1024
_BACKUP_NAME = re.compile(r"^backup-[A-Za-z0-9][A-Za-z0-9._-]*\.(?:db|note)$")
_SAFE_KIND = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
_restore_thread_lock = threading.Lock()
_restore_in_progress = threading.Event()


def maintenance_active() -> bool:
    return _restore_in_progress.is_set()


def daily_backup_filename(day=None) -> str:
    day = day or dt.date.today()
    return f"backup-{day.strftime('%Y%m%d')}-daily.db"


def safe_backup_path(filename: str, backup_dir=BACKUP_DIR) -> Path:
    """Resolve one plain backup filename without allowing path traversal."""
    if not isinstance(filename, str) or not _BACKUP_NAME.fullmatch(filename):
        raise ValueError("Invalid backup filename")
    root = Path(backup_dir).resolve()
    path = (root / filename).resolve()
    if path.parent != root or path.name != filename:
        raise ValueError("Invalid backup filename")
    return path


def validate_sqlite_database(path, require_schema=False):
    """Check SQLite consistency without opening the candidate for writes."""
    path = Path(path)
    try:
        uri = path.resolve(strict=True).as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        try:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA trusted_schema=OFF")
            result = conn.execute("PRAGMA integrity_check").fetchall()
            if not result or any(row[0].lower() != "ok" for row in result):
                messages = "; ".join(str(row[0]) for row in result[:3])
                raise ValueError(f"SQLite integrity check failed: {messages}")
            if require_schema:
                tables = {row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"users", "products"}.issubset(tables):
                    raise ValueError("Not a UniversaPOS database")
        finally:
            conn.close()
    except ValueError:
        raise
    except (OSError, sqlite3.Error) as exc:
        raise ValueError(f"Invalid SQLite database: {exc}") from exc


def sqlite_online_snapshot(destination, db_path=DB_PATH):
    """Write a consistent committed SQLite snapshot to *destination*."""
    if BACKEND != "sqlite":
        raise ValueError("SQLite snapshots are unavailable on this backend")
    destination = Path(destination)
    source = sqlite3.connect(
        Path(db_path).resolve(strict=True).as_uri() + "?mode=ro",
        uri=True, timeout=30)
    dest = None
    try:
        dest = sqlite3.connect(str(destination))
        source.backup(dest)
        dest.commit()
    finally:
        if dest is not None:
            dest.close()
        source.close()
    validate_sqlite_database(destination)


def _unique_backup_path(backup_dir, stem: str, suffix: str) -> Path:
    candidate = backup_dir / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = backup_dir / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


def create_backup(conn, kind="manual", note="", *, db_path=DB_PATH,
                  backup_dir=BACKUP_DIR) -> str:
    """Create a backup and its metadata row, returning the plain filename."""
    if not _SAFE_KIND.fullmatch(kind or ""):
        raise ValueError("Invalid backup kind")
    note = str(note or "")[:1000]
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = ".note" if BACKEND != "sqlite" else ".db"
    if kind == "daily" and BACKEND == "sqlite":
        filename = daily_backup_filename()
        final = backup_dir / filename
    else:
        final = _unique_backup_path(backup_dir, f"backup-{stamp}-{kind}", suffix)
        filename = final.name

    if BACKEND != "sqlite":
        final.write_text(
            f"UniversaPOS runs on {BACKEND}. Use the server's native backup "
            f"tool. Requested kind={kind} note={note} at {shop_now()}\n",
            encoding="utf-8")
    elif final.exists() and kind == "daily":
        # An orphaned file from an interrupted metadata insert is still the
        # one permitted daily snapshot; validate before adopting it.
        validate_sqlite_database(final, require_schema=True)
    else:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".backup-", suffix=".db", dir=str(backup_dir))
        os.close(fd)
        tmp = Path(tmp_name)
        try:
            sqlite_online_snapshot(tmp, db_path=db_path)
            os.replace(tmp, final)
        finally:
            tmp.unlink(missing_ok=True)

    conn.execute(
        "INSERT INTO backups(filename, kind, note, created_at) VALUES(?,?,?,?)",
        (filename, kind, note, shop_now()))
    return filename


def rolling_daily_backup(conn, keep=14, *, db_path=DB_PATH,
                         backup_dir=BACKUP_DIR):
    """Create exactly today's daily snapshot and prune old daily metadata."""
    keep = max(int(keep), 1)
    filename = daily_backup_filename()
    row = conn.execute(
        "SELECT 1 FROM backups WHERE filename=?", (filename,)).fetchone()
    path = Path(backup_dir) / filename
    if not row or not path.is_file():
        create_backup(conn, kind="daily", note="Automatic daily backup",
                      db_path=db_path, backup_dir=backup_dir)
    rows = conn.execute(
        "SELECT id, filename FROM backups WHERE kind='daily' ORDER BY id DESC"
    ).fetchall()
    for old in rows[keep:]:
        try:
            candidate = safe_backup_path(old["filename"], backup_dir)
            if candidate.parent == Path(backup_dir).resolve():
                candidate.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        conn.execute("DELETE FROM backups WHERE id=?", (old["id"],))
    return filename


class _MaintenanceLock:
    """Serialize recovery operations in this process and across helpers."""

    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.handle = None

    def __enter__(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.data_dir / ".restore.lock", "a+b")
        _lock_file(self.handle, True)
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            _lock_file(self.handle, False)
        finally:
            self.handle.close()


def _fsync_directory(path):
    try:
        fd = os.open(str(path), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def restore_validated_database(staged_db, *, db_path=DB_PATH,
                               backup_dir=BACKUP_DIR, data_dir=DATA_DIR) -> str:
    """Atomically install an already validated SQLite DB; return safety name.

    The process must be restarted afterwards: other open connections cannot be
    revoked by the current application architecture.
    """
    if BACKEND != "sqlite":
        raise ValueError("File restore is only available for SQLite")
    staged_db = Path(staged_db)
    validate_sqlite_database(staged_db, require_schema=True)
    db_path = Path(db_path)
    data_dir = Path(data_dir)
    with _restore_thread_lock, _MaintenanceLock(data_dir):
        _restore_in_progress.set()
        try:
            conn = sqlite3.connect(str(db_path), timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                safety = create_backup(conn, kind="pre-restore",
                                       note="before database restore",
                                       db_path=db_path, backup_dir=backup_dir)
                conn.commit()
            finally:
                conn.close()

            # Refuse a restore when SQLite reports that checkpointing is blocked.
            raw = sqlite3.connect(str(db_path), timeout=30)
            try:
                checkpoint = raw.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if checkpoint and checkpoint[0]:
                    raise ValueError("Database is busy; stop writes before restoring")
            finally:
                raw.close()
            for suffix in ("-wal", "-shm"):
                Path(f"{db_path}{suffix}").unlink(missing_ok=True)
            if os.environ.get("POS_LOCAL"):
                localtime.convert(staged_db)  # an older backup still holds UTC times
            os.replace(staged_db, db_path)
            _fsync_directory(db_path.parent)
            # the restored database does not know the safety copy: list it, so it can be restored
            conn = sqlite3.connect(str(db_path), timeout=30)
            try:
                conn.execute("INSERT INTO backups(filename, kind, note, created_at) VALUES(?,?,?,?)",
                             (safety, "pre-restore", "before database restore", shop_now()))
                conn.commit()
            finally:
                conn.close()
            return safety
        finally:
            _restore_in_progress.clear()


def restore_backup(filename, *, db_path=DB_PATH, backup_dir=BACKUP_DIR,
                   data_dir=DATA_DIR) -> str:
    """Validate and atomically restore a named SQLite backup."""
    source = safe_backup_path(filename, backup_dir)
    if source.suffix != ".db" or not source.is_file() or source.is_symlink():
        raise FileNotFoundError("Backup not found")
    validate_sqlite_database(source, require_schema=True)
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".restore-", suffix=".db",
                                    dir=str(data_dir))
    os.close(fd)
    staged = Path(tmp_name)
    try:
        shutil.copyfile(source, staged)
        validate_sqlite_database(staged, require_schema=True)
        return restore_validated_database(
            staged, db_path=db_path, backup_dir=backup_dir, data_dir=data_dir)
    finally:
        staged.unlink(missing_ok=True)


def _member_parts(info: zipfile.ZipInfo):
    name = info.filename
    if (not name or "\x00" in name or "\\" in name or name.startswith("/")
            or re.match(r"^[A-Za-z]:", name)):
        raise ValueError("Unsafe path in package")
    raw_parts = name.split("/")
    if raw_parts[-1] == "":
        raw_parts.pop()
    if (not raw_parts or any(part in ("", ".", "..") for part in raw_parts)
            or PurePosixPath(name).is_absolute()):
        raise ValueError("Unsafe path in package")
    mode = info.external_attr >> 16
    file_type = stat.S_IFMT(mode)
    if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
        raise ValueError("Package contains a non-regular file")
    if file_type == stat.S_IFLNK:
        raise ValueError("Package links are not allowed")
    return raw_parts


def safe_package_destination(root, info: zipfile.ZipInfo) -> Path:
    """Canonical extraction destination, constrained beneath *root*."""
    root = Path(root).resolve()
    parts = _member_parts(info)
    dest = root.joinpath(*parts)
    resolved = dest.resolve(strict=False)
    if resolved != root and root not in resolved.parents:
        raise ValueError("Unsafe path in package")
    return resolved


def extract_package(package_path, staging_dir):
    """Validate and safely extract a package into an empty staging directory.

    Returns ``(database_path, [(staged_file, relative_destination), ...])``.
    Only the database, manifest/settings JSON, and regular ``files/`` members
    are accepted. Declared and actual expanded sizes are both capped.
    """
    staging_dir = Path(staging_dir)
    try:
        archive = zipfile.ZipFile(package_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise ValueError("That file is not a valid package zip") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > MAX_PACKAGE_MEMBERS:
            raise ValueError("Package contains too many files")
        names = set()
        expanded = 0
        for info in infos:
            if info.flag_bits & 0x1:
                raise ValueError("Encrypted package members are not supported")
            if info.filename in names:
                raise ValueError("Package contains duplicate paths")
            names.add(info.filename)
            if info.file_size < 0 or info.file_size > MAX_PACKAGE_MEMBER_BYTES:
                raise ValueError("A package member is too large")
            expanded += info.file_size
            if expanded > MAX_PACKAGE_EXPANDED_BYTES:
                raise ValueError("Package expands beyond the allowed size")
            parts = _member_parts(info)
            if info.is_dir():
                if parts[0] != "files":
                    raise ValueError("Unexpected directory in package")
                continue
            if parts[0] == "files":
                if len(parts) < 2:
                    raise ValueError("Invalid uploaded-file path in package")
            elif info.filename not in {
                    "universapos.db", "settings.json", "manifest.json"}:
                raise ValueError("Unexpected file in package")
            safe_package_destination(staging_dir, info)
        if "universapos.db" not in names:
            raise ValueError("The package is missing universapos.db")

        db_path = None
        uploaded = []
        actual_total = 0
        for info in infos:
            if info.is_dir() or info.filename in {"settings.json", "manifest.json"}:
                continue
            dest = safe_package_destination(staging_dir, info)
            dest.parent.mkdir(parents=True, exist_ok=True)
            actual = 0
            with archive.open(info, "r") as src, open(dest, "xb") as out:
                while True:
                    chunk = src.read(min(1024 * 1024,
                                         MAX_PACKAGE_MEMBER_BYTES + 1 - actual))
                    if not chunk:
                        break
                    actual += len(chunk)
                    actual_total += len(chunk)
                    if (actual > MAX_PACKAGE_MEMBER_BYTES
                            or actual_total > MAX_PACKAGE_EXPANDED_BYTES):
                        raise ValueError("Package expands beyond the allowed size")
                    out.write(chunk)
            if actual != info.file_size:
                raise ValueError("Package member size does not match its metadata")
            if info.filename == "universapos.db":
                db_path = dest
            else:
                uploaded.append((dest, PurePosixPath(*_member_parts(info))))
        validate_sqlite_database(db_path, require_schema=True)
        return db_path, uploaded

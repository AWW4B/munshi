"""Backup, restore, export and deletion of the shop's database (product plan 04 section 3.3).

Munshi never uploads any of this. A backup is a single .munshibak file the owner can put anywhere they choose (a USB drive, a NAS
folder, a folder their own cloud-drive client syncs). The database inside is already encrypted, and the file also carries the
recovery-wrapped key, so it can be opened on a new PC with the recovery key and nothing else.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

from .custom import CustomTables
from .db import ShopDatabase, sqlcipher3
from .keys import KeyFile, KeyError_, seal, unwrap_with_recovery_key

SUFFIX = ".munshibak"
FORMAT = 1


class BackupError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(db: ShopDatabase, directory: str | Path, destination: str | Path, keep: int | None = None) -> Path:
    """Write a consistent copy of the live database (no need to stop anything) into `destination`. Returns the new file."""
    directory, destination = Path(directory), Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    keyfile = KeyFile(directory / "keys.json")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = destination / f"munshi-backup-{stamp}{SUFFIX}"
    counter = 1
    while target.exists():
        counter += 1
        target = destination / f"munshi-backup-{stamp}-{counter}{SUFFIX}"
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "shop.db"
        if db.encryption == "sqlcipher":
            key = keyfile.database_key()
            dest = sqlcipher3.connect(str(copy))
            dest.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
        else:
            import sqlite3

            dest = sqlite3.connect(str(copy))
        try:
            with db._lock:
                db._conn.backup(dest)
        finally:
            dest.close()
        manifest = {"format": FORMAT, "created_at": time.time(), "schema_version": db.schema_version, "encryption": db.encryption, "sha256": _sha256(copy), "bytes": copy.stat().st_size}
        partial = target.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_STORED) as archive:        # the content is already encrypted; compression would add nothing
            archive.write(copy, "shop.db")
            archive.writestr("manifest.json", json.dumps(manifest))
            if keyfile.exists():
                archive.writestr("recovery.json", json.dumps(keyfile.read()["recovery"]))
        os.replace(partial, target)
    db.audit("backup.create", f"{target.name} ({manifest['bytes']} bytes)")
    if keep:
        for old in sorted(destination.glob(f"munshi-backup-*{SUFFIX}"))[:-keep]:
            old.unlink()
    return target


def verify_backup(path: str | Path) -> dict:
    """Checks the archive and the database checksum. Does not need any key. Returns the manifest."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            digest = hashlib.sha256()
            with archive.open("shop.db") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise BackupError("That is not a valid Munshi backup, or it is damaged.") from None
    if manifest.get("format") != FORMAT:
        raise BackupError("This backup was made by a newer version of Munshi. Update Munshi first.")
    if digest.hexdigest() != manifest["sha256"]:
        raise BackupError("The backup is damaged (its checksum does not match).")
    return manifest


def restore_backup(path: str | Path, directory: str | Path, recovery_key: str, *, replace: bool = False) -> ShopDatabase:
    """Restore into `directory` (a new PC, or after a failure). The recovery key opens the backup; the key is then re-protected for
    THIS computer. An existing database is never overwritten unless replace=True, and even then it is moved aside, not deleted."""
    directory = Path(directory)
    manifest = verify_backup(path)
    directory.mkdir(parents=True, exist_ok=True)
    existing = directory / "shop.db"
    if existing.exists() and not replace:
        raise BackupError("This computer already has a shop database. Restoring would replace it; confirm that you want to.")
    with zipfile.ZipFile(path) as archive:
        wrapped = json.loads(archive.read("recovery.json")) if "recovery.json" in archive.namelist() else None
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            archive.extract("shop.db", scratch)
            candidate = Path(scratch) / "shop.db"
            if manifest["encryption"] == "sqlcipher":
                if wrapped is None:
                    raise BackupError("This backup has no recovery information.")
                try:
                    key = unwrap_with_recovery_key(wrapped, recovery_key)
                except KeyError_ as exc:
                    raise BackupError(str(exc)) from None
                probe = ShopDatabase(candidate, key, create=False)
                problems = probe.all("PRAGMA integrity_check")
                probe.close()
                if problems != [{"integrity_check": "ok"}]:
                    raise BackupError("The backup opened but failed its integrity check.")
            else:
                key = None
            stamp = time.strftime("%Y%m%d-%H%M%S")
            if existing.exists():
                for suffix in ("", "-wal", "-shm"):
                    old = Path(str(existing) + suffix)
                    if old.exists():
                        old.rename(Path(str(old) + f".replaced-{stamp}"))
            shutil.move(str(candidate), str(existing))
    keyfile = KeyFile(directory / "keys.json")
    if key is not None:
        if keyfile.exists():
            keyfile.path.rename(directory / f"keys.json.replaced-{stamp}")
        keyfile.write(sealed=seal(key), recovery=wrapped)
    db = ShopDatabase(existing, key, allow_plaintext=key is None)
    db.audit("backup.restore", f"from {Path(path).name}")
    return db


def export_everything(db: ShopDatabase, destination: str | Path) -> Path:
    """A zip of CSV files, one per table, readable in any spreadsheet. Spreadsheet formulas in cells are neutralised."""
    import csv
    import io

    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"munshi-export-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    custom = CustomTables(db)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for table in ("customers", "suppliers", "products", "entries", "entry_items", "stock_moves", "local_audit"):
            rows = db.all(f"SELECT * FROM {table}")
            out = io.StringIO()
            writer = csv.writer(out, lineterminator="\n")
            if rows:
                writer.writerow(rows[0].keys())
                for row in rows:
                    writer.writerow([CustomTables._safe_cell(v) for v in row.values()])
            archive.writestr(f"{table}.csv", out.getvalue())
        for table in custom.list_tables(include_archived=True):
            archive.writestr(f"custom-{table['label'][:40]}.csv".replace("/", "-").replace("\\", "-"), custom.export_csv(table["id"]))
    db.audit("export.all", target.name)
    return target


def delete_everything(db: ShopDatabase, directory: str | Path, typed: str) -> list[str]:
    """Owner action (the caller has already checked the PIN). The key file is destroyed first, so even if a copy of the encrypted file
    survives somewhere (an old backup, a disk sector) it cannot be opened; then the files are overwritten once and removed. Returns the
    backups in the default folder that remain and that the owner must delete themselves."""
    if typed.strip().upper() != "DELETE":
        raise BackupError("Type DELETE to confirm.")
    directory = Path(directory)
    db.close()
    keyfile = directory / "keys.json"
    if keyfile.exists():
        keyfile.write_bytes(os.urandom(max(64, keyfile.stat().st_size)))
        keyfile.unlink()
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(directory / "shop.db") + suffix)
        if path.exists():
            size = path.stat().st_size
            with path.open("r+b") as handle:
                handle.write(os.urandom(size))
                handle.flush()
                os.fsync(handle.fileno())
            path.unlink()
    return sorted(str(p) for p in (directory / "backups").glob(f"*{SUFFIX}")) if (directory / "backups").exists() else []

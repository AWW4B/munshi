"""Bounded, local POS discovery. Callers must obtain consent before each operation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SKIP_DIRS = {"node_modules", "vendor", "venv", "__pycache__", "dist", "build", "logs", "Windows", "System32"}
DB_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".db3", ".mdb", ".accdb", ".mdf", ".bak"}
SOURCE_SUFFIXES = {".py", ".php", ".js", ".ts", ".cs", ".java", ".sql", ".prisma"}
SECRET_NAME = re.compile(r"password|passwd|secret|token|credential|api.?key|private.?key|session|card.?number|cvv", re.I)
PRIVATE_NAME = re.compile(r"email|phone|mobile|address|birth|cnic|ssn|customer.?name|client.?name|full.?name|first.?name|last.?name|^name$", re.I)


def quote(name: str) -> str:
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError("Invalid database identifier.")
    return '"' + name.replace('"', '""') + '"'


def identity(path: Path) -> list[int]:
    stat = path.stat()
    return [stat.st_dev, stat.st_ino]


def scoped_path(root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = root / path
    # Refuse symlinks at every level, including links pointing back inside the root.
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Choose a regular file inside the approved folder; links are not followed.")
    if not resolved.is_file():
        raise ValueError("Choose a regular file.")
    return resolved


def scan_folder(folder: str, *, max_entries: int = 5000, max_depth: int = 6) -> dict:
    raw = Path(folder).expanduser()
    if any(p.is_symlink() for p in (raw, *raw.parents)):
        raise ValueError("Choose the actual folder, not a symbolic link.")
    root = raw.resolve(strict=True)
    if not root.is_dir() or root == Path(root.anchor):
        raise ValueError("Choose a POS folder, not the whole drive.")
    databases, sources, projects = [], [], []
    pending, seen, skipped, truncated = [(root, 0)], 0, 0, False
    while pending and not truncated:
        directory, depth = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    seen += 1
                    if seen > max_entries:
                        truncated = True
                        break
                    name = entry.name
                    if name.startswith(".") or entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if name not in SKIP_DIRS and depth < max_depth:
                            pending.append((Path(entry.path), depth + 1))
                        elif name not in SKIP_DIRS:
                            truncated = True
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    path = Path(entry.path)
                    item = {"path": str(path), "relative": str(path.relative_to(root))}
                    suffix = path.suffix.lower()
                    if suffix in DB_SUFFIXES:
                        databases.append({**item, "supported": suffix in {".sqlite", ".sqlite3", ".db", ".db3"}})
                    elif suffix in SOURCE_SUFFIXES and not SECRET_NAME.search(name):
                        if len(sources) < 300:
                            sources.append(item)
                    if name in {"composer.json", "package.json", "pyproject.toml", "manage.py", "artisan"}:
                        projects.append(str(path.parent))
        except (PermissionError, FileNotFoundError):
            skipped += 1
    return {"root": str(root), "databases": sorted(databases, key=lambda x: x["path"]),
            "sources": sorted(sources, key=lambda x: x["path"]), "projects": sorted(set(projects)),
            "entries_checked": min(seen, max_entries), "truncated": truncated, "unreadable_folders": skipped,
            "note": "Names only were inspected. Database and source contents have not been opened."}


def inspect_source(root: Path, paths: list[str]) -> dict:
    if not isinstance(paths, list) or not 1 <= len(paths) <= 5 or not all(isinstance(p, str) for p in paths):
        raise ValueError("Choose between one and five source files.")
    files = []
    for value in paths:
        path = scoped_path(root, value)
        if path.suffix.lower() not in SOURCE_SUFFIXES or SECRET_NAME.search(path.name) or any(p.name.startswith(".") for p in path.relative_to(root).parents):
            raise ValueError("That file is not an allowed source file.")
        with path.open("rb") as source:
            raw = source.read(32_769)
        text = raw[:32_768].decode("utf-8", errors="replace")
        # Report only structural clues, never full code/configuration or literal credentials.
        patterns = {
            "tables": r"(?:CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?|(?:Schema::create|Table|table)\s*\(\s*['\"])([A-Za-z_][A-Za-z0-9_]*)",
            "classes": r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)",
            "functions": r"\b(?:def|function)\s+([A-Za-z_][A-Za-z0-9_]*)",
        }
        safe_lines = "\n".join(line for line in text.splitlines() if not SECRET_NAME.search(line))
        hints = {key: sorted(set(re.findall(pattern, safe_lines, re.I)))[:50] for key, pattern in patterns.items()}
        engines = [name for name in ("sqlite", "mysql", "postgres", "sqlserver") if name in safe_lines.lower()]
        files.append({"file": str(path.relative_to(root)), **hints, "database_hints": engines, "truncated": len(raw) > 32_768})
    return {"files": files, "note": "Only structural hints are shown. No source is executed or uploaded."}


@contextmanager
def readonly(path: Path, expected_identity: list[int] | None = None, timeout: float = 3):
    if path.is_symlink() or (expected_identity is not None and identity(path) != expected_identity):
        raise ValueError("The selected database file changed. Connect and approve it again.")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + timeout
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        yield conn
    finally:
        conn.close()


def connect_database(root: Path, value: str) -> dict:
    path = scoped_path(root, value)
    with path.open("rb") as source:
        if source.read(16) != b"SQLite format 3\x00":
            raise ValueError("This is not a SQLite database. MySQL, PostgreSQL, SQL Server and Access need another connector.")
    file_id = identity(path)
    with readonly(path, file_id) as conn:
        conn.execute("PRAGMA schema_version").fetchone()
    return {"path": str(path), "identity": file_id, "engine": "sqlite", "read_only": True}


def read_schema(conn: sqlite3.Connection) -> dict:
    # table_list distinguishes ordinary tables from virtual/shadow tables; never read views.
    entries = conn.execute("PRAGMA table_list").fetchall()
    tables = []
    for _, name, kind, *_ in entries:
        if kind != "table" or name.startswith("sqlite_"):
            continue
        columns = [{"name": r[1], "type": r[2], "nullable": not bool(r[3]), "primary_key": bool(r[5])}
                   for r in conn.execute(f"PRAGMA table_info({quote(name)})")]
        if len(columns) > 300 or len(tables) >= 200:
            raise ValueError("Schema is too large for this connector (200 tables, 300 columns per table).")
        keys = [{"table": r[2], "from": r[3], "to": r[4]} for r in conn.execute(f"PRAGMA foreign_key_list({quote(name)})")]
        indexes = [{"name": r[1], "unique": bool(r[2]),
                    "columns": [c[2] for c in conn.execute(f"PRAGMA index_info({quote(r[1])})")]}
                   for r in conn.execute(f"PRAGMA index_list({quote(name)})")]
        tables.append({"name": name, "columns": columns, "foreign_keys": keys, "indexes": indexes})
    return {"engine": "sqlite", "tables": sorted(tables, key=lambda x: x["name"])}


def schema_hash(schema: dict) -> str:
    return hashlib.sha256(json.dumps(schema, sort_keys=True).encode()).hexdigest()


def inspect_schema(database: dict) -> dict:
    with readonly(Path(database["path"]), database["identity"]) as conn:
        return read_schema(conn)


def sample_table(database: dict, schema: dict, table_name: str, *, count: bool = False) -> dict:
    table = next((t for t in schema["tables"] if t["name"] == table_name), None)
    if table is None or SECRET_NAME.search(table_name):
        raise ValueError("Choose a non-sensitive table from the approved schema.")
    columns = [c["name"] for c in table["columns"] if not SECRET_NAME.search(c["name"])]
    with readonly(Path(database["path"]), database["identity"]) as conn:
        if schema_hash(read_schema(conn)) != schema_hash(schema):
            raise ValueError("Schema changed. Read and approve it again.")
        # Only this ordinary table may be read, including if its schema changes mid-request.
        def authorize(action, a, b, _db, _trigger):
            if action == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_READ and a == table_name and (b in columns or b == ""):
                return sqlite3.SQLITE_OK
            if action == sqlite3.SQLITE_FUNCTION and b in {"count", "substr", "cast"}:
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        conn.set_authorizer(authorize)
        if count:
            return {"table": table_name, "row_count": conn.execute(f"SELECT COUNT(*) FROM {quote(table_name)}").fetchone()[0]}
        if not columns:
            return {"table": table_name, "columns": [], "rows": []}
        # Bound both the number and the width of cells; never read sensitive column values.
        select = ", ".join("'[redacted]'" if PRIVATE_NAME.search(c) else f"substr(CAST({quote(c)} AS TEXT), 1, 120)" for c in columns)
        rows = conn.execute(f"SELECT {select} FROM {quote(table_name)} LIMIT 3").fetchall()
        return {"table": table_name, "columns": columns, "rows": [list(r) for r in rows],
                "note": "Up to 3 local rows; common personal fields are masked. Review before sharing anything."}

"""A normalized description of a local SQLite database's structure: its schema profile.

The profile is metadata only. It records tables, columns, declared types, primary and foreign keys, indexes and row
counts. It never reads a row's contents -- discovery and mapping work from names and structure alone, so nothing a
customer bought or owes is needed to understand the shape of the database.

The same code reads every kind of source, because to SQLite they are all the same thing:

  default    the shop's own Munshi database (agent/munshi_agent/localdb), created empty on first run
  custom     tables the owner builds in the app, which live in that same database
  imported   an existing POS file (NexoPOS or any other) the owner points at, or a CSV imported into a custom table

`introspect(conn)` takes any DB-API connection with SQLite's PRAGMAs -- sqlite3 for a POS file, sqlcipher3 for the
shop's encrypted database -- and returns the profile as plain JSON-able data. `fingerprint(profile)` hashes the
structure (not the row counts), so a mapping can tell when the schema it was confirmed against has changed.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

PROFILE_VERSION = 1
MAX_TABLES = 300
MAX_COLUMNS = 400

# SQLite's own type-affinity rules (https://www.sqlite.org/datatype3.html, section 3.1), applied in order.
_AFFINITY_RULES = (("INT", "INTEGER"), ("CHAR", "TEXT"), ("CLOB", "TEXT"), ("TEXT", "TEXT"),
                   ("BLOB", "BLOB"), ("REAL", "REAL"), ("FLOA", "REAL"), ("DOUB", "REAL"))
_DATE_NAME = re.compile(r"(^|_)(date|dated|dt|ts|day|time|at|on|timestamp|created|updated|expir\w*|dob)($|_)", re.I)
_BOOL_NAME = re.compile(r"^(is|has|can|should|track|enabled?|active|archived|deleted)(_|$)|_(flag|enabled|active)$", re.I)


def affinity(declared: str | None) -> str:
    """The column affinity SQLite itself would give a declared type."""
    upper = (declared or "").upper()
    if not upper:
        return "BLOB"
    for needle, result in _AFFINITY_RULES:
        if needle in upper:
            return result
    return "NUMERIC"


def kind_of(name: str, declared: str | None) -> str:
    """A coarse value kind -- number, text, date or bool -- from the declared type and the column's name.

    SQLite stores dates as text or numbers and booleans as integers, so the declared type alone cannot say what a
    column means. The name is a hint, never a certainty; mapping weighs it as one signal among several."""
    upper, aff = (declared or "").upper(), affinity(declared)
    if "BOOL" in upper or (aff == "INTEGER" and _BOOL_NAME.search(name)):
        return "bool"
    if "DATE" in upper or "TIME" in upper or _DATE_NAME.search(name):
        return "date"
    if aff in ("INTEGER", "REAL", "NUMERIC"):
        return "number"
    return "text"


def quote(name: str) -> str:
    """An identifier, quoted. Only ever applied to names that came out of the profile, never to user text."""
    if not isinstance(name, str) or not name or "\x00" in name:
        raise ValueError("Invalid database identifier.")
    return '"' + name.replace('"', '""') + '"'


def _rows(conn, sql: str) -> list[tuple]:
    return [tuple(r) for r in conn.execute(sql).fetchall()]


def _table_names(conn) -> list[str]:
    """Ordinary tables only: no views, no SQLite internals, no full-text-search shadow tables."""
    try:
        listed = _rows(conn, "PRAGMA table_list")
        names = [r[1] for r in listed if r[2] == "table" and r[0] == "main"]
    except Exception:  # noqa: BLE001 - PRAGMA table_list arrived in SQLite 3.37; older builds list sqlite_master instead
        names = [r[0] for r in _rows(conn, "SELECT name FROM sqlite_master WHERE type = 'table'")]
    return sorted(n for n in names if not n.startswith("sqlite_"))


def introspect(conn, *, row_counts: bool = True) -> dict:
    """The schema profile of an open connection. Reads structure, and row counts if asked -- never row contents."""
    tables = []
    for name in _table_names(conn):
        if len(tables) >= MAX_TABLES:
            raise ValueError(f"This database has more than {MAX_TABLES} tables, more than a shop database should.")
        q = quote(name)
        info = _rows(conn, f"PRAGMA table_info({q})")
        if len(info) > MAX_COLUMNS:
            raise ValueError(f"Table {name} has more than {MAX_COLUMNS} columns.")
        columns = []
        primary_key = []
        for cid, column, declared, notnull, default, pk in info:
            columns.append({"name": column, "type": declared or "", "affinity": affinity(declared),
                            "kind": kind_of(column, declared), "nullable": not bool(notnull),
                            "primary_key": bool(pk)})
            if pk:
                primary_key.append((pk, column))
        foreign: dict[int, dict] = {}
        for row in _rows(conn, f"PRAGMA foreign_key_list({q})"):
            fk_id, _seq, target, source, to = row[0], row[1], row[2], row[3], row[4]
            entry = foreign.setdefault(fk_id, {"table": target, "columns": [], "to": []})
            entry["columns"].append(source)
            entry["to"].append(to)
        indexes = []
        for row in _rows(conn, f"PRAGMA index_list({q})"):
            index_name, unique = row[1], bool(row[2])
            cols = [c[2] for c in _rows(conn, f"PRAGMA index_info({quote(index_name)})")]
            indexes.append({"name": index_name, "unique": unique, "columns": cols})
        count = None
        if row_counts:
            try:
                count = int(conn.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0])
            except Exception:  # noqa: BLE001 - a table that cannot be counted is still a table
                count = None
        tables.append({
            "name": name,
            "row_count": count,
            "columns": columns,
            "primary_key": [c for _, c in sorted(primary_key)],
            "foreign_keys": sorted(foreign.values(), key=lambda f: (f["table"], f["columns"])),
            "indexes": sorted(indexes, key=lambda i: i["name"]),
        })
    profile = {"version": PROFILE_VERSION, "tables": tables}
    profile["fingerprint"] = fingerprint(profile)
    return profile


def fingerprint(profile: dict) -> str:
    """A hash of the structure: names, types, keys. Row counts are left out -- adding a sale is not a schema change."""
    shape = [
        {"name": t["name"],
         "columns": [[c["name"], c["type"].upper(), c["primary_key"]] for c in t["columns"]],
         "foreign_keys": t["foreign_keys"]}
        for t in profile["tables"]
    ]
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()


@contextmanager
def readonly(path: str | Path, timeout_s: float = 5.0):
    """A read-only connection to a POS file. It cannot write even if asked to: the file is opened read-only and
    query_only is on. trusted_schema is off, so a crafted schema cannot run functions while it is read."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("The POS database is a link to another file. Point Munshi at the file itself.")
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0, check_same_thread=False)
    try:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("PRAGMA trusted_schema = OFF")
        if timeout_s:
            import time

            deadline = time.monotonic() + timeout_s
            conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 10_000)
        yield conn
    finally:
        conn.close()


def introspect_path(path: str | Path, *, row_counts: bool = True) -> dict:
    with readonly(path) as conn:
        return introspect(conn, row_counts=row_counts)


# ---------------------------------------------------------------------------- reading a profile
def table(profile: dict, name: str) -> dict | None:
    return next((t for t in profile["tables"] if t["name"] == name), None)


def column(profile: dict, table_name: str, column_name: str) -> dict | None:
    found = table(profile, table_name)
    return next((c for c in found["columns"] if c["name"] == column_name), None) if found else None


def has_column(profile: dict, table_name: str, column_name: str) -> bool:
    return column(profile, table_name, column_name) is not None


def summary(profile: dict, tables: list[str] | None = None) -> str:
    """The profile as text a model or a person can read: names, kinds and keys, nothing from a row."""
    lines = []
    for t in profile["tables"]:
        if tables is not None and t["name"] not in tables:
            continue
        cols = ", ".join(f"{c['name']} {c['kind']}{' PK' if c['primary_key'] else ''}" for c in t["columns"])
        fks = "; ".join(f"{','.join(f['columns'])} -> {f['table']}({','.join(f['to'])})" for f in t["foreign_keys"])
        count = "" if t["row_count"] is None else f" ({t['row_count']} rows)"
        lines.append(f"Table {t['name']}{count}: {cols}" + (f"\n  Foreign keys: {fks}" if fks else ""))
    return "\n".join(lines)

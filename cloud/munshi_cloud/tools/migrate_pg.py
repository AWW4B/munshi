"""Move an existing SQLite deployment into PostgreSQL (product plan M1.4):

    python -m munshi_cloud migrate-to-postgres --from munshi-cloud.sqlite --to postgresql://user:pass@host/db [--skip table ...] [--dry-run]

The target database is prepared first (all tables and migrations, exactly as `setup` does). The copy then runs in dependency order, in
one transaction per table, and every table is checked afterwards: same row count and the same content hash. Nothing is read from or
written to the source except reads, so a failed or interrupted run loses nothing and can be repeated after clearing the target.
The target must be EMPTY (apart from its schema); the tool refuses otherwise instead of mixing two histories.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass, field

BATCH = 500
ALWAYS_SKIP = {"schema_migrations"}          # the target records its own


@dataclass
class TableReport:
    table: str
    source_rows: int
    copied: int
    verified: bool
    note: str = ""


@dataclass
class MigrationReport:
    tables: list[TableReport] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems and all(t.verified for t in self.tables)


def _fingerprint(rows) -> str:
    """Order-independent (the two engines sort text differently): hash the rows after sorting their canonical forms."""
    canonical = sorted(json.dumps([_plain(v) for v in row], ensure_ascii=False, default=str, separators=(",", ":")) for row in rows)
    return hashlib.sha256(chr(10).join(canonical).encode()).hexdigest()


def _plain(value):
    if isinstance(value, float) and value == int(value) and abs(value) < 1e15:
        return float(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    return value


def _source_tables(conn: sqlite3.Connection) -> list[str]:
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    shadow = {n for n in names if any(n.startswith(v + "_") for v in names if v.endswith("_fts"))}      # FTS5's internal tables
    return [n for n in names if n not in shadow]


def _dependency_order(target, tables: list[str]) -> list[str]:
    rows = target._all(
        "SELECT cl.relname AS child, pl.relname AS parent FROM pg_constraint c JOIN pg_class cl ON cl.oid = c.conrelid JOIN pg_class pl ON pl.oid = c.confrelid "
        "JOIN pg_namespace n ON n.oid = cl.relnamespace WHERE c.contype = 'f' AND n.nspname = current_schema()")
    parents: dict[str, set[str]] = {t: set() for t in tables}
    for r in rows:
        if r["child"] in parents and r["parent"] in parents and r["child"] != r["parent"]:
            parents[r["child"]].add(r["parent"])
    ordered, done = [], set()
    while len(ordered) < len(tables):
        ready = sorted(t for t in tables if t not in done and parents[t] <= done)
        if not ready:                      # a cycle: fall back to name order rather than loop forever
            ready = sorted(t for t in tables if t not in done)
        for t in ready:
            ordered.append(t)
            done.add(t)
    return ordered


def migrate(source_path: str, target_url: str, *, skip: set[str] | None = None, dry_run: bool = False) -> MigrationReport:
    from ..db import open_database  # noqa: F401  (imported so a missing driver fails early with a clear message)
    from ..store import Store

    report = MigrationReport()
    if not os.path.exists(source_path):
        report.problems.append(f"The source file {source_path} does not exist.")
        return report
    skip = set(skip or ()) | ALWAYS_SKIP
    saved = {k: os.environ.get(k) for k in ("MUNSHI_DATABASE_URL", "MUNSHI_DATABASE_SCHEMA_PREFIX")}
    os.environ["MUNSHI_DATABASE_URL"] = target_url
    os.environ.pop("MUNSHI_DATABASE_SCHEMA_PREFIX", None)
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    try:
        from .. import setup as setup_module

        ok, detail = setup_module._apply_schema(target_url, "")
        if not ok:
            report.problems.append(detail)
            return report
        target = Store("")
        try:
            names = [t for t in _source_tables(source) if t not in skip]
            known = {r["table_name"] for r in target._all("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema()")}
            missing = [t for t in names if t not in known]
            if missing:
                report.problems.append("These source tables do not exist in the target schema (a newer source?): " + ", ".join(missing))
                return report
            already = [t for t in names if target._one(f"SELECT 1 AS x FROM {t} LIMIT 1")]
            if already and not dry_run:
                report.problems.append("The target already holds data (" + ", ".join(already[:5]) + "). Use an empty database.")
                return report
            for table in _dependency_order(target, names):
                report.tables.append(_copy_table(source, target, table, dry_run))
        finally:
            target.close()
    finally:
        source.close()
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    return report


def _copy_table(source: sqlite3.Connection, target, table: str, dry_run: bool) -> TableReport:
    columns = [r[1] for r in source.execute(f"PRAGMA table_info({table})")]
    target_columns = {r["column_name"] for r in target._all("SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = ?", (table,))}
    usable = [c for c in columns if c in target_columns]
    dropped = [c for c in columns if c not in target_columns]
    total = source.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    if dry_run:
        return TableReport(table, total, 0, True, "dry run: not copied")
    names = ", ".join(usable)
    cursor = source.execute(f"SELECT {names} FROM {table}")
    copied = 0
    with target._tx() as c:
        while True:
            batch = cursor.fetchmany(BATCH)
            if not batch:
                break
            for row in batch:
                c.execute(f"INSERT INTO {table} ({names}) VALUES ({', '.join('?' * len(usable))})", [bytes(v) if isinstance(v, memoryview) else v for v in row])
            copied += len(batch)
        # (inside the transaction only c.execute may be used: the store's lock is already held)
        keys = c.execute("SELECT a.attname AS name FROM pg_attribute a JOIN pg_class cl ON cl.oid = a.attrelid WHERE cl.relname = ? AND a.attidentity <> '' AND a.attnum > 0", (table,)).fetchall()
        for k in keys:                       # explicit ids were copied: move the sequence past them so new rows do not collide
            c.execute(f"SELECT setval(pg_get_serial_sequence('{table}', '{k['name']}'), GREATEST((SELECT COALESCE(MAX({k['name']}), 0) FROM {table}), 1))")
    src_hash = _fingerprint(source.execute(f"SELECT {names} FROM {table}").fetchall())
    dst_rows = target._all(f"SELECT {names} FROM {table}")
    dst_hash = _fingerprint([tuple(r[c] for c in usable) for r in dst_rows])
    verified = copied == total == len(dst_rows) and (src_hash == dst_hash)
    note = ("; columns not in the target were left out: " + ", ".join(dropped)) if dropped else ""
    if not verified and copied == total == len(dst_rows):
        note += "; content differs after copy (value types)"
    return TableReport(table, total, copied, verified, note.lstrip("; "))

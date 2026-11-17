"""PostgreSQL backend (product plan M1.1).

It runs the application's own SQL through `translate` so that the code has a single dialect and every test can run on both engines.
One connection per process behind a lock, exactly like the SQLite backend: handlers already call the store synchronously, so this
keeps behaviour identical while the process count (not the connection count) provides parallelism. Writers in different processes
are NOT serialised the way SQLite's BEGIN IMMEDIATE serialises them; a read-modify-write that must be exclusive across processes
needs SELECT ... FOR UPDATE (none of the current flows depends on cross-process exclusivity: one shop is served by one process).
"""

from __future__ import annotations

import re
import threading
import time
from contextlib import contextmanager
from decimal import Decimal
from functools import lru_cache

import psycopg
from psycopg.adapt import Dumper, Loader
from psycopg.pq import Format

from .translate import translate_script, translate_statement

MIGRATION_LOCK = 7_743_001      # pg_advisory_xact_lock key: one process migrates at a time


class Row(dict):
    """A dict that also answers row[0], the way sqlite3.Row does."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _row_factory(cursor):
    names = [column.name for column in cursor.description] if cursor.description else []
    return lambda values: Row(zip(names, values))


class _Numeric(Loader):
    """SUM/AVG/ROUND come back from PostgreSQL as NUMERIC. SQLite returned ints and floats; keep that."""

    def load(self, data):
        text = bytes(data).decode()
        return float(text) if "." in text else int(text) if text.lstrip("-").isdigit() else float(Decimal(text))


class _BoolAsInt(Dumper):
    format = Format.TEXT
    oid = psycopg.postgres.types["int8"].oid

    def dump(self, obj):
        return b"1" if obj else b"0"


def _clean(params):
    """PostgreSQL text cannot hold NUL (0x00); SQLite stored it. A NUL in user text is never meaningful, so it is dropped on the way in."""
    if not params:
        return None
    if isinstance(params, dict):
        return {k: v.replace("\x00", "") if isinstance(v, str) else v for k, v in params.items()}
    return tuple(v.replace("\x00", "") if isinstance(v, str) else v for v in params)


@lru_cache(maxsize=2048)
def _translated(sql: str) -> str:
    return translate_statement(sql, None)


class _Cursor:
    """What `with db._tx() as c: c.execute(...)` gives callers: execute() returns a cursor with fetchone/fetchall/rowcount."""

    dialect = "postgresql"

    def __init__(self, db: "PostgresDatabase", connection):
        self._db, self._connection = db, connection

    def execute(self, sql: str, params=()):
        return self._connection.execute(self._db.translate(sql), _clean(params))


class PostgresDatabase:
    dialect = "postgresql"

    def __init__(self, url: str, schema: str | None = None):
        self.url, self.schema = url, schema
        self._lock = threading.Lock()
        self._table_cache: dict[str, tuple[list[str], list[str]]] = {}
        self._conn_ = None
        self._connect()
        with self._lock:
            self._conn_.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK,))
            try:
                self._conn_.execute("CREATE EXTENSION IF NOT EXISTS citext")
                if schema:
                    self._conn_.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            finally:
                self._conn_.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK,))
        self._connect()      # reconnect so search_path includes the (now existing) schema

    # ---- connection
    def _connect(self) -> None:
        options = f"-c search_path={self.schema},public" if self.schema and self._conn_ is not None else None
        if self._conn_ is not None:
            self._conn_.close()
        self._conn_ = psycopg.connect(self.url, autocommit=True, row_factory=_row_factory, options=options)
        self._conn_.adapters.register_loader("numeric", _Numeric)
        self._conn_.adapters.register_dumper(bool, _BoolAsInt)

    @property
    def _conn(self):
        """Autocommit, translating connection for code (and tests) that write `store._conn.execute(sql, params)` directly."""
        return _Cursor(self, self._conn_)

    def _live(self):
        if self._conn_.closed or self._conn_.broken:
            self._connect()
        return self._conn_

    def translate(self, sql: str) -> str:
        match = re.match(r"\s*INSERT\s+OR\s+REPLACE", sql, re.IGNORECASE)
        return translate_statement(sql, self._table_info) if match else _translated(sql)

    def _table_info(self, table: str):
        if table not in self._table_cache:
            conn = self._conn_
            columns = [r[0] for r in conn.execute("SELECT a.attname FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum", (table,)).fetchall()]
            keys = [r[0] for r in conn.execute(
                "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = %s::regclass AND i.indisprimary ORDER BY array_position(i.indkey, a.attnum)", (table,)).fetchall()]
            self._table_cache[table] = (columns, keys)
        return self._table_cache[table]

    # ---- schema
    def extend(self, schema: str) -> None:
        with self._lock:
            conn = self._live()
            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
                for statement in translate_script(schema):
                    conn.execute(statement)
            self._table_cache.clear()

    def migrate(self, migrations) -> list[int]:
        """Same contract as the SQLite backend: ascending, each in its own transaction, a failure leaves no version row.
        A migration written as a function receives a connection whose `.dialect` is 'postgresql' and must branch on it."""
        applied_now = []
        with self._lock:
            conn = self._live()
            for version, steps in sorted(migrations, key=lambda m: m[0]):
                with conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
                    if conn.execute("SELECT 1 FROM schema_migrations WHERE version = %s", (version,)).fetchone():
                        continue
                    if callable(steps):
                        steps(_Cursor(self, conn))
                    else:
                        for statement in steps:
                            conn.execute(self.translate(statement))
                    conn.execute("INSERT INTO schema_migrations VALUES (%s, %s)", (version, time.time()))
                applied_now.append(version)
            self._table_cache.clear()
        return applied_now

    # ---- queries
    @contextmanager
    def tx(self):
        with self._lock:
            conn = self._live()
            with conn.transaction():
                yield _Cursor(self, conn)

    def one(self, sql: str, params=()) -> dict | None:
        with self._lock:
            row = self._live().execute(self.translate(sql), _clean(params)).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._live().execute(self.translate(sql), _clean(params)).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._conn_.close()

    def drop_schema(self) -> None:
        """Test isolation: remove this instance's schema."""
        if self.schema:
            with self._lock:
                self._conn_.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')

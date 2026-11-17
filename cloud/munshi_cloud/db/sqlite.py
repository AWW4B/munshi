"""SQLite backend: one connection in WAL mode behind a lock. Used for development, the tests and the single-process pilot."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager


class SqliteDatabase:
    dialect = "sqlite"

    def __init__(self, path: str):
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA foreign_keys=ON")

    def extend(self, schema: str) -> None:
        """Let feature modules (telemetry, memory, shop records) add their own tables to the same database. Idempotent."""
        with self._lock:
            self._conn.executescript(schema)

    def migrate(self, migrations) -> list[int]:
        """Apply each migration that has not been recorded, in ascending order, each in its own transaction.

        A failing migration rolls back completely and leaves no version row, so it is retried on the next start.
        Foreign keys are switched off around each one (required by SQLite's table-rebuild procedure) and the result
        is checked with foreign_key_check before it commits.
        """
        applied_now = []
        with self._lock:
            done = {row[0] for row in self._conn.execute("SELECT version FROM schema_migrations")}
            for version, steps in sorted(migrations, key=lambda m: m[0]):
                if version in done:
                    continue
                self._conn.execute("PRAGMA foreign_keys=OFF")
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                    try:
                        if callable(steps):
                            steps(self._conn)
                        else:
                            for statement in steps:
                                self._conn.execute(statement)
                        if self._conn.execute("PRAGMA foreign_key_check").fetchall():
                            raise sqlite3.IntegrityError(f"migration {version} left dangling foreign keys")
                        self._conn.execute("INSERT INTO schema_migrations VALUES (?, ?)", (version, time.time()))
                        self._conn.execute("COMMIT")
                    except BaseException:
                        self._conn.execute("ROLLBACK")
                        raise
                finally:
                    self._conn.execute("PRAGMA foreign_keys=ON")
                applied_now.append(version)
        return applied_now

    @contextmanager
    def tx(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def one(self, sql: str, params=()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._conn.close()

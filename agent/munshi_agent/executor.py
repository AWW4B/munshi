"""Run compiled queries against the shop database with independent local safeguards.

Even if the compiler had a bug, the connection here cannot write: the file is
opened read-only, query_only is on, and an authorizer rejects every operation
other than reading allow-listed tables. A progress handler enforces the timeout.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import date

from .compiler import compile_spec
from .datasets import DENIED_COLUMNS, READ_TABLES

_ALLOWED_FUNCTIONS = frozenset(
    {"date", "julianday", "round", "coalesce", "nullif", "trim", "max", "min", "sum", "avg", "count", "cast", "like"}
)


class QueryTimeout(Exception):
    pass


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool
    elapsed_ms: int


class Executor:
    def __init__(self, db_path: str, timeout_s: float = 5.0):
        self._uri = "file:" + db_path.replace("\\", "/") + "?mode=ro"
        self._timeout_s = timeout_s

    def run(self, spec: dict, today: date | None = None) -> QueryResult:
        query = compile_spec(spec, today or date.today())
        started = time.monotonic()
        conn = sqlite3.connect(self._uri, uri=True, timeout=2.0, check_same_thread=False)
        try:
            conn.execute("PRAGMA query_only = ON")
            conn.set_authorizer(_authorize)
            deadline = started + self._timeout_s
            conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
            try:
                rows = conn.execute(query.sql, query.params).fetchmany(query.limit + 1)
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc):
                    raise QueryTimeout() from exc
                raise
        finally:
            conn.close()
        return QueryResult(
            columns=query.columns,
            rows=[list(r) for r in rows[: query.limit]],
            truncated=len(rows) > query.limit,
            elapsed_ms=int((time.monotonic() - started) * 1000),
        )


def _authorize(action, arg1, arg2, _db, _trigger):
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        if arg1 not in READ_TABLES or (arg1, arg2) in DENIED_COLUMNS:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK if (arg2 or "").lower() in _ALLOWED_FUNCTIONS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY

"""Run a fixed-screen query against the shop's database: read-only, and only what the mapping names.

The safeguards are independent of each other, so a bug in one does not open the database:

  1. the connection is read-only (a POS file is opened with mode=ro; the shop's own database with query_only on);
  2. SQLite's authorizer allows reading exactly the (table, column) pairs derive.py recorded for this mapping, and
     nothing else -- no writes, no other tables, no columns the mapping does not name, no functions outside a short
     list;
  3. a progress handler stops a query that runs too long;
  4. the spec was validated against the catalog before it was compiled, and every value in it is a bound parameter.

No model is involved and no AI quota is spent: the fixed screens are pure, deterministic SQL.
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from typing import Callable

from munshi_protocol import SpecError, validate_spec

from . import derive
from .compiler import compile_spec

ALLOWED_FUNCTIONS = frozenset({"date", "julianday", "round", "coalesce", "nullif", "trim", "max", "min", "sum", "avg", "count",
                               "like", "abs", "ifnull"})


class QueryTimeout(Exception):
    pass


class Unavailable(SpecError):
    """The dataset this spec needs cannot be built from the shop's mapping yet. The message says why, for the owner."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool
    elapsed_ms: int


def authorizer(reads: set[tuple[str, str]]):
    """An authorizer that allows reading only `reads`, for the duration of one query."""
    tables = {t for t, _ in reads}

    def authorize(action, arg1, arg2, _db, _trigger):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            # "" is SQLite reading a table without naming a column (a COUNT, a join on rowid): allowed for a table we read.
            if (arg1, arg2) in reads or (arg2 == "" and arg1 in tables):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            return sqlite3.SQLITE_OK if (arg2 or "").lower() in ALLOWED_FUNCTIONS else sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_DENY

    return authorize


class Executor:
    """Runs specs for one shop. `connect` opens a read-only connection to its database each time it is called."""

    def __init__(self, connect: Callable[[], AbstractContextManager], mapping: dict, timeout_s: float = 5.0):
        self.connect, self.mapping, self.timeout_s = connect, mapping, timeout_s

    def run(self, spec: dict, today: date | None = None) -> QueryResult:
        today = today or date.today()
        clean = validate_spec(spec)
        built = derive.build(self.mapping, today)
        dataset = clean["dataset"]
        if dataset not in built.sql:
            raise Unavailable(built.unavailable.get(dataset) or f"{dataset} is not available for this shop's database.")
        query = compile_spec(spec, today, dataset_sql=built.sql)
        started = time.monotonic()
        with self.connect() as conn:
            conn.execute("PRAGMA query_only = ON")
            conn.set_authorizer(authorizer(built.reads))
            deadline = started + self.timeout_s
            conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
            try:
                rows = conn.execute(query.sql, query.params).fetchmany(query.limit + 1)
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc):
                    raise QueryTimeout() from exc
                raise
            finally:
                conn.set_authorizer(None)
                conn.set_progress_handler(None, 0)
        return QueryResult(columns=query.columns, rows=[list(r) for r in rows[: query.limit]],
                           truncated=len(rows) > query.limit, elapsed_ms=int((time.monotonic() - started) * 1000))

    def available(self, today: date | None = None) -> dict[str, list[str]]:
        return derive.available(self.mapping, today)

    def unavailable(self, today: date | None = None) -> dict[str, str]:
        return derive.build(self.mapping, today or date.today()).unavailable

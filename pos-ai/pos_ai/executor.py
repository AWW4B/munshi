"""Authorized read-only execution of tenant-scoped TEMP views.

Raw main-table reads are denied unless SQLite reports that they originate from
an approved TEMP view.  This is the enforcement boundary, not the LLM prompt.
"""
from __future__ import annotations

import sqlite3
import time

from .config import QUERY_TIMEOUT_S, ROW_LIMIT
from .tenant import is_hidden_column, is_hidden_table

SQLITE_DENY = 1
SQLITE_OK = 0
SQLITE_READ, SQLITE_SELECT, SQLITE_FUNCTION, SQLITE_RECURSIVE = 20, 21, 31, 33


def execute(conn: sqlite3.Connection, sql: str, allowed_tables: set[str],
            row_limit: int = ROW_LIMIT, timeout_s: float = QUERY_TIMEOUT_S) -> tuple[list[str], list[list]]:
    views = {t.lower() for t in allowed_tables if not is_hidden_table(t)}

    def authorizer(action, arg1, arg2, dbname, source):  # noqa: ANN001
        if action == SQLITE_READ:
            table = (arg1 or "").lower()
            column = (arg2 or "").lower()
            origin = (source or "").lower()
            if is_hidden_column(column):
                return SQLITE_DENY
            if dbname == "temp" and not origin:
                return SQLITE_OK if table in views else SQLITE_DENY
            if dbname == "main" and origin in views:
                # A protected parent (users) may be used only for its scope keys,
                # never to expose user rows/columns to the query.
                if is_hidden_table(table) and column not in {"id", "business_id"}:
                    return SQLITE_DENY
                return SQLITE_OK
            # Includes main.sales, sqlite_master and every unscoped base read.
            return SQLITE_DENY
        if action in (SQLITE_SELECT, SQLITE_RECURSIVE):
            return SQLITE_OK
        if action == SQLITE_FUNCTION:
            return SQLITE_DENY if (arg2 or "").lower() == "load_extension" else SQLITE_OK
        return SQLITE_DENY

    deadline = time.monotonic() + max(0.01, timeout_s)
    steps = {"n": 0}
    budget = max(1, int(timeout_s * 20000))

    def progress() -> int:
        steps["n"] += 1
        return 1 if steps["n"] > budget or time.monotonic() > deadline else 0

    conn.set_authorizer(authorizer)
    conn.set_progress_handler(progress, 100)
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description] if cur.description else []
        rows = [[_jsonable(v) for v in r] for r in cur.fetchmany(max(1, row_limit))]
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        if "interrupt" in msg.lower():
            raise ValueError("Query exceeded the execution budget and was aborted.") from exc
        if "not authorized" in msg.lower() or "authorization denied" in msg.lower():
            raise ValueError("Blocked: raw or non-approved table access is not allowed.") from exc
        raise ValueError(f"SQL error: {msg}") from exc
    finally:
        conn.set_authorizer(None)
        conn.set_progress_handler(None, 0)

    return cols, rows


def _jsonable(v):
    if isinstance(v, bytes):
        return v.decode("utf-8", errors="replace")
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:  # noqa: BLE001
            return str(v)
    return v

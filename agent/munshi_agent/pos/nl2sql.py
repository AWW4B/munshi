"""A free-text question about the shop, answered from its own database. From pos-agent.zip's agent.py (`ask`, `safe`,
`context`, `make_engine`), reshaped for Munshi.

    question -> relevant tables from the schema index -> the model writes one SELECT -> it is checked -> it runs here,
    read-only -> the answer is phrased

What changed from the zip, and why:
  * The model is reached through `chat`, which in the shop server is the Munshi cloud's AI proxy with the shop's
    enrolled token. Nothing here holds or reads an API key.
  * The context sent to the model is schema only (names, kinds, joins), never sample rows or column values.
  * Result rows go to the model to phrase the answer only while MUNSHI_AGENT_SEND_ROWS is on (the default, by the
    owner's decision), capped at MAX_ROWS_TO_MODEL. Off, the answer is phrased here from the result without the model.
  * The SQL is executed with sqlite3 directly rather than SQLAlchemy, under the same SQLite authorizer idea the zip
    used -- now allowing only the owner's chosen tables, never a column whose name looks secret, and only a short list
    of functions -- plus a row cap and a time limit.

The checks on model-written SQL are layered, so none of them has to be perfect:
  1. statement allowlist: one statement, starting SELECT or WITH, no write or schema keywords (`safe`);
  2. table allowlist: every table it reads from must be one the owner chose (`safe`);
  3. the connection is read-only and query_only;
  4. SQLite's authorizer refuses anything but reading the chosen tables' non-secret columns.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from contextlib import AbstractContextManager
from typing import Callable

from . import profile as P
from .rag import Rag

MAX_ROWS = 200
MAX_ROWS_TO_MODEL = 50
TIMEOUT_S = 5.0
SECRET_NAME = re.compile(r"password|passwd|secret|token|credential|api.?key|private.?key|session|card.?number|cvv|pin_?hash|salt", re.I)
BAD = re.compile(r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|truncate|grant|exec|merge|vacuum|reindex|"
                 r"load_extension|writefile|readfile)\b", re.I)
FUNCTIONS = frozenset({"date", "datetime", "time", "julianday", "strftime", "unixepoch", "round", "abs", "coalesce", "ifnull", "nullif",
                       "trim", "ltrim", "rtrim", "upper", "lower", "length", "substr", "substring", "replace", "instr", "printf",
                       "format", "max", "min", "sum", "total", "avg", "count", "group_concat", "like", "glob", "cast", "iif",
                       "typeof"})

Chat = Callable[..., str]

# The reply the model must give for a question: one statement, or none and why. Strict, so the provider enforces it.
SQL_SCHEMA = {"type": "object", "properties": {"sql": {"type": ["string", "null"]}, "reason": {"type": "string"}},
              "required": ["sql", "reason"], "additionalProperties": False}


class Refused(ValueError):
    """The model's SQL broke a rule. The message is safe to show the owner."""


def send_rows_enabled(env=None) -> bool:
    """MUNSHI_AGENT_SEND_ROWS: on (default) | off. A single switch, so it can be turned off without a code change."""
    env = os.environ if env is None else env
    return (env.get("MUNSHI_AGENT_SEND_ROWS") or "on").strip().lower() not in ("off", "0", "false", "no")


def safe(sql: str, allowed: list[str]) -> str:
    """The statement and table allowlist. Returns the SQL without a trailing semicolon, or raises Refused."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql or ";" in sql or not re.match(r"(?is)^\s*(select|with)\b", sql) or BAD.search(sql):
        raise Refused("Only a single read-only SELECT is allowed.")
    if sqlite3.complete_statement(sql + ";") is False:
        raise Refused("That is not a complete statement.")
    ctes = {c.lower() for c in re.findall(r"\b(\w+)\s+as\s*\(", sql, re.I)}
    ok = {t.lower() for t in allowed} | ctes
    for table in re.findall(r'\b(?:from|join)\s+[`"\[]?([\w.]+)', sql, re.I):
        if table.split(".")[-1].lower() not in ok:
            raise Refused(f"The table {table!r} is not one you allowed Munshi to read.")
    return sql


def readable(prof: dict, allowed: list[str]) -> set[tuple[str, str]]:
    """(table, column) pairs model-written SQL may read: the owner's tables, minus anything named like a secret."""
    out = set()
    for t in prof["tables"]:
        if t["name"] in allowed and not SECRET_NAME.search(t["name"]):
            out.update((t["name"], c["name"]) for c in t["columns"] if not SECRET_NAME.search(c["name"]))
    return out


def authorizer(reads: set[tuple[str, str]]):
    tables = {t for t, _ in reads}

    def authorize(action, arg1, arg2, _db, _trigger):
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if (arg1, arg2) in reads or (arg2 == "" and arg1 in tables):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            return sqlite3.SQLITE_OK if (arg2 or "").lower() in FUNCTIONS else sqlite3.SQLITE_DENY
        if action == getattr(sqlite3, "SQLITE_RECURSIVE", 33):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    return authorize


def run(connect: Callable[[], AbstractContextManager], sql: str, reads: set[tuple[str, str]]) -> tuple[list[str], list[list]]:
    with connect() as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.set_authorizer(authorizer(reads))
        deadline = time.monotonic() + TIMEOUT_S
        conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        try:
            cursor = conn.execute(sql)
            columns = [d[0] for d in cursor.description or []]
            rows = [list(r) for r in cursor.fetchmany(MAX_ROWS)]
        finally:
            conn.set_authorizer(None)
            conn.set_progress_handler(None, 0)
    return columns, json.loads(json.dumps(rows, default=str))


def context(question: str, prof: dict, rag: Rag, embed, allowed: list[str], glossary: str = "") -> str:
    """The schema text the model sees: the tables the question seems to be about, their joins, the owner's business
    definitions and verified examples. Names and kinds only."""
    hits = rag.retrieve(question, embed([question])[0]) if rag.d else []
    tables: list[str] = []
    for h in hits:
        if h["table"] and h["table"] not in tables:
            tables.append(h["table"])
    for doc in (rag.d or {}).get("docs", []):
        if doc["kind"] == "table" and doc["table"] in tables:
            tables += [t for t in doc["fks"] if t not in tables]
    tables = [t for t in tables if t in allowed][:8] or allowed[:8]
    schema = P.summary(prof, tables)
    joins = "\n".join(h["text"] for h in (rag.d or {}).get("docs", []) if h["kind"] == "join" and h["table"] in tables)
    examples = "\n\n".join(h["text"] for h in hits if h["kind"] == "example")[:3000]
    return f"SCHEMA:\n{schema}\n\nJOINS:\n{joins}\n\nBUSINESS DEFINITIONS:\n{glossary}\n\nVERIFIED EXAMPLES:\n{examples}"


def phrase_locally(question: str, columns: list[str], rows: list[list]) -> str:
    """An answer without the model: used when result rows must not leave the computer."""
    if not rows:
        return "No matching records."
    if len(rows) == 1 and len(columns) == 1:
        return f"{columns[0].replace('_', ' ')}: {rows[0][0]}"
    shown = "; ".join(", ".join(f"{c}={v}" for c, v in zip(columns, r)) for r in rows[:5])
    more = f" (and {len(rows) - 5} more)" if len(rows) > 5 else ""
    return f"{len(rows)} result{'s' if len(rows) != 1 else ''}: {shown}{more}"


def ask(question: str, *, prof: dict, rag: Rag, embed, chat: Chat, connect: Callable[[], AbstractContextManager],
        allowed: list[str], glossary: str = "", send_rows: bool | None = None) -> dict:
    """Answer one question. Returns {answer, sql, columns, rows, rows_sent_to_model}."""
    if not allowed:
        raise Refused("Choose which tables Munshi may read first.")
    send_rows = send_rows_enabled() if send_rows is None else send_rows
    reads = readable(prof, allowed)
    ctx = context(question, prof, rag, embed, allowed, glossary)
    messages = [
        {"role": "system", "content": "You write SQLite SQL for a shop's point-of-sale database. Use only the tables and columns "
                                      "given; respect the business definitions. Write one read-only SELECT, with LIMIT 200 unless "
                                      "aggregating. Reply in JSON: {\"sql\": \"...\", \"reason\": \"\"} or {\"sql\": null, "
                                      "\"reason\": \"why it cannot be answered\"}.\n\n" + ctx},
        {"role": "user", "content": question},
    ]
    columns: list[str] = []
    rows: list[list] = []
    sql = None
    for attempt in range(2):
        out = json.loads(chat(messages=messages, json_mode=True, json_schema=SQL_SCHEMA, schema_name="sql_answer", temperature=0))
        if not out.get("sql"):
            return {"answer": out.get("reason") or "I couldn't answer that from your records.", "sql": None, "columns": [],
                    "rows": [], "rows_sent_to_model": 0}
        sql = safe(out["sql"], allowed)
        try:
            columns, rows = run(connect, sql, reads)
            break
        except sqlite3.DatabaseError as exc:
            if attempt:
                raise Refused(f"The query could not run: {str(exc)[:200]}") from exc
            messages += [{"role": "assistant", "content": json.dumps(out)},
                         {"role": "user", "content": f"That failed: {str(exc)[:300]}. Fix the SQL."}]
    if send_rows:
        sent = rows[:MAX_ROWS_TO_MODEL]
        answer = chat(temperature=0, json_mode=False, messages=[
            {"role": "system", "content": "Answer the shopkeeper's question briefly and clearly from the query result. No SQL talk."},
            {"role": "user", "content": f"Question: {question}\nColumns: {columns}\nRows (first {MAX_ROWS_TO_MODEL}): {sent}"}])
        return {"answer": answer, "sql": sql, "columns": columns, "rows": rows, "rows_sent_to_model": len(sent)}
    return {"answer": phrase_locally(question, columns, rows), "sql": sql, "columns": columns, "rows": rows, "rows_sent_to_model": 0}

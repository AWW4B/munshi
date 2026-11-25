"""Read-only, unqualified-view SQL validator.

Validation is intentionally only the first layer.  executor.py independently
authorizes SQLite reads, so parser edge cases cannot turn into raw-table access.
"""
from __future__ import annotations

import re

from .tenant import is_hidden_table

BAD_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|replace|"
    r"truncate|grant|revoke|exec|execute|merge|vacuum|reindex|analyze|load_extension)\b",
    re.IGNORECASE,
)
FROM_JOIN_RE = re.compile(r"\b(?:from|join)\s+[`\"\[]?([A-Za-z_][\w]*)", re.IGNORECASE)
QUALIFIED_FROM_RE = re.compile(
    r"\b(?:from|join)\s+(?:[`\"\[]?[A-Za-z_]\w*[`\"\]]?|\([^)]*\))\s*\.", re.IGNORECASE
)
START_RE = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
CTE_RE = re.compile(r"\b([A-Za-z_]\w*)\s+as\s*\(", re.IGNORECASE)
STRING_RE = re.compile(r"'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|`(?:``|[^`])*`|\[(?:[^\]])*\]")


class SqlBlocked(ValueError):
    """Raised when generated SQL violates the read-only policy."""


def _keywords_only(sql: str) -> str:
    # Keywords in string literals/quoted identifiers are data, not SQL tokens.
    return STRING_RE.sub(" ", sql)


def validate(sql: str, allowed_tables: set[str]) -> str:
    if not sql or not sql.strip():
        raise SqlBlocked("Empty SQL.")
    sql = sql.strip().rstrip(";").strip()

    if ";" in sql:
        raise SqlBlocked("Only a single statement is allowed.")
    if "--" in sql or "/*" in sql or "*/" in sql:
        raise SqlBlocked("SQL comments are not allowed.")
    if not START_RE.match(sql):
        raise SqlBlocked("Only SELECT queries are allowed.")
    searchable = _keywords_only(sql)
    if BAD_KEYWORDS.search(searchable):
        raise SqlBlocked("Blocked: write/DDL keywords are not allowed.")
    if QUALIFIED_FROM_RE.search(searchable):
        raise SqlBlocked("Schema-qualified/raw table names are not allowed; use approved views only.")

    ctes = {c.lower() for c in CTE_RE.findall(searchable)}
    allowed = {t.lower() for t in allowed_tables if not is_hidden_table(t)} | ctes

    for table in FROM_JOIN_RE.findall(searchable):
        if table.lower() == "select":
            continue
        if table.lower() not in allowed:
            raise SqlBlocked(f"Blocked: table '{table}' is not in the approved table list.")

    return sql

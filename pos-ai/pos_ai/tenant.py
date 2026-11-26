"""Physical tenant isolation using request-local SQLite TEMP views.

The LLM only sees unqualified view names.  Each view scopes its base table to one
business, and the executor's authorizer permits base-table reads only when they
originate from one of these views.  Consequently neither omitting a WHERE clause
nor explicitly naming ``main.<table>`` can bypass tenant isolation.
"""
from __future__ import annotations

import sqlite3

from .config import HIDDEN_COLUMNS, HIDDEN_TABLES

# Tables without business_id whose rows are reached through a tenant-owned parent.
# child: (parent, child foreign key, parent key)
PARENT_LINKS = {
    "sale_items": ("sales", "sale_id", "id"),
    "payments": ("sales", "sale_id", "id"),
    "purchase_items": ("purchases", "purchase_id", "id"),
    "stock_movements": ("products", "product_id", "id"),
    "shifts": ("users", "user_id", "id"),
    "bb_fields": ("bb_tables", "table_id", "id"),
}

# Schema-only metadata which is safe to share; unknown unscoped tables are denied.
GLOBAL_TABLES = {"cfields"}


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def is_hidden_table(name: str) -> bool:
    lowered = name.lower()
    return lowered in HIDDEN_TABLES or lowered.startswith("sqlite_")


def is_hidden_column(name: str) -> bool:
    lowered = name.lower()
    return (
        lowered in HIDDEN_COLUMNS
        or lowered.endswith(("_password", "_password_hash", "_token", "_secret", "_secret_key", "_api_key"))
        or lowered in {"apikey", "passwd", "credential", "credentials"}
    )


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(f"PRAGMA main.table_info({quote(table)})").fetchall()
    return [r[1] for r in rows if not is_hidden_column(r[1])]


def _declared_parent(conn: sqlite3.Connection, table: str) -> tuple[str, str, str] | None:
    """Find a declared FK to a directly tenant-owned table, if one exists."""
    for fk in conn.execute(f"PRAGMA main.foreign_key_list({quote(table)})").fetchall():
        parent = fk[2]
        parent_cols = [r[1] for r in conn.execute(f"PRAGMA main.table_info({quote(parent)})").fetchall()]
        if "business_id" in parent_cols:
            return parent, fk[3], fk[4] or "id"
    return None


def _view_definition(conn: sqlite3.Connection, table: str, business_id: int) -> str | None:
    cols = _columns(conn, table)
    if not cols:
        return None
    col_sql = ", ".join(f"scope.{quote(c)}" for c in cols)
    base = f"main.{quote(table)}"

    if table == "businesses":
        predicate = "scope.id = " + str(business_id)
    elif "business_id" in _columns(conn, table):
        predicate = "scope.business_id = " + str(business_id)
    elif table.startswith("cx_"):
        # Builder rows belong to the bb_tables record with the matching tname.
        literal = table.replace("'", "''")
        predicate = (
            "EXISTS (SELECT 1 FROM main.bb_tables AS tenant_parent "
            f"WHERE tenant_parent.tname = '{literal}' "
            f"AND tenant_parent.business_id = {business_id})"
        )
    elif table.startswith("cf_") and table[3:]:
        # UniversaPOS extension-field rows share the core entity primary key.
        predicate = (
            f"EXISTS (SELECT 1 FROM main.{quote(table[3:])} AS tenant_parent "
            f"WHERE tenant_parent.id = scope.id AND tenant_parent.business_id = {business_id})"
        )
    else:
        link = PARENT_LINKS.get(table) or _declared_parent(conn, table)
        if link:
            parent, child_key, parent_key = link
            predicate = (
                f"EXISTS (SELECT 1 FROM main.{quote(parent)} AS tenant_parent "
                f"WHERE tenant_parent.{quote(parent_key)} = scope.{quote(child_key)} "
                f"AND tenant_parent.business_id = {business_id})"
            )
        elif table in GLOBAL_TABLES:
            predicate = "1 = 1"
        else:
            # Default deny: an unscoped/unknown table is never exposed to the LLM.
            return None

    return f"SELECT {col_sql} FROM {base} AS scope WHERE {predicate}"


def apply_tenant_views(conn: sqlite3.Connection, business_id: int) -> set[str]:
    """Create scoped TEMP views and return their names.

    ``business_id`` is converted to int before interpolation because SQLite VIEW
    definitions cannot contain bound parameters.  No other user input is used.
    """
    if isinstance(business_id, bool):
        raise ValueError("A valid business_id is required.")
    try:
        business_id = int(business_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("A valid business_id is required.") from exc
    if business_id < 1:
        raise ValueError("A valid business_id is required.")

    rows = conn.execute(
        "SELECT name FROM main.sqlite_master "
        "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    views: set[str] = set()
    for row in rows:
        table = row[0]
        if is_hidden_table(table):
            continue
        definition = _view_definition(conn, table, business_id)
        if definition is None:
            continue
        conn.execute(f"CREATE TEMP VIEW {quote(table)} AS {definition}")
        views.add(table)
    return views

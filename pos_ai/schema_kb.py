"""Schema introspection over tenant-scoped TEMP views.

All row counts and sample values are read through those views, never from raw
base tables.  Thus retrieval prompts contain only tenant-local metadata.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import config
from .tenant import is_hidden_column, is_hidden_table, quote

PURPOSE = {
    "businesses": "The current shop/tenant (id, name)",
    "products": "Product catalog: sku, barcode, name, cost/sale price, tax, stock quantity, min stock",
    "categories": "Product categories (name, parent_id)",
    "sales": "Sales receipts: subtotal, discount, tax, total, paid, change_due, status, receipt_no",
    "sale_items": "Line items of each sale: product, qty, unit_price, discount, tax, total",
    "payments": "Payments recorded against sales: method, amount, reference",
    "customers": "Customers with phone/email and outstanding balance",
    "suppliers": "Suppliers with phone/email and outstanding balance",
    "expenses": "Business expenses: category, amount, paid_to, note",
    "purchases": "Purchases from suppliers: ref, total",
    "purchase_items": "Line items of purchases: product, qty, cost_price, total",
    "stock_movements": "Stock in/out adjustments per product: qty (+in/-out), reason",
    "units": "Units of measure (pcs, kg, ...)",
    "shifts": "Cashier shifts",
    "bb_tables": "No-code Builder custom lists visible to the current shop",
    "bb_fields": "Field definitions of Builder custom lists",
    "cfields": "Extension fields added to core entities",
}

KNOWN_JOINS = [
    "sale_items.sale_id = sales.id",
    "sale_items.product_id = products.id",
    "sales.customer_id = customers.id",
    "payments.sale_id = sales.id",
    "products.category_id = categories.id",
    "products.unit_id = units.id",
    "purchases.supplier_id = suppliers.id",
    "purchase_items.purchase_id = purchases.id",
    "purchase_items.product_id = products.id",
    "stock_movements.product_id = products.id",
]


def connect_ro(path: str | None = None) -> sqlite3.Connection:
    """Open a dynamic/custom POS path read-only, with a bounded connect wait."""
    p = Path(config.resolve_db_path(path)).resolve()
    # as_uri correctly escapes spaces, '?' and '#' in custom POS_DATA_DIR paths.
    conn = sqlite3.connect(
        p.as_uri() + "?mode=ro", uri=True, timeout=config.DB_CONNECT_TIMEOUT_S
    )
    conn.row_factory = sqlite3.Row
    return conn


def list_tables(conn: sqlite3.Connection) -> list[str]:
    """List scoped TEMP views when present; otherwise only safe base names."""
    scoped = conn.execute(
        "SELECT name FROM temp.sqlite_master WHERE type='view' ORDER BY name"
    ).fetchall()
    if scoped:
        return [r["name"] for r in scoped if not is_hidden_table(r["name"])]
    rows = conn.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r["name"] for r in rows if not is_hidden_table(r["name"])]


def table_columns(conn: sqlite3.Connection, table: str) -> list[dict]:
    cols = []
    for r in conn.execute(f"PRAGMA table_info({quote(table)})"):
        if is_hidden_column(r["name"]):
            continue
        cols.append({"name": r["name"], "type": r["type"] or "TEXT", "pk": bool(r["pk"])})
    return cols


def _fk_neighbors(conn: sqlite3.Connection, table: str) -> list[str]:
    out = []
    for r in conn.execute(f"PRAGMA foreign_key_list({quote(table)})"):
        if not is_hidden_table(r["table"]):
            out.append(f"{r['from']} → {r['table']}.{r['to'] or 'id'}")
    return out


def _sample_values(conn: sqlite3.Connection, table: str, col: str, cap: int = 12) -> list[str]:
    """Read small enum samples through the already-scoped view only."""
    try:
        n = conn.execute(f"SELECT COUNT(*) FROM {quote(table)}").fetchone()[0]
        if n == 0 or n > 5000:
            return []
        rows = conn.execute(
            f"SELECT DISTINCT {quote(col)} FROM {quote(table)} "
            f"WHERE {quote(col)} IS NOT NULL LIMIT {cap}"
        ).fetchall()
        vals = [str(r[0])[:100] for r in rows]
        return vals if 0 < len(vals) <= cap else []
    except sqlite3.Error:
        return []


def table_doc(conn: sqlite3.Connection, table: str, is_business_table: bool) -> dict:
    cols = table_columns(conn, table)
    try:
        n_rows = conn.execute(f"SELECT COUNT(*) FROM {quote(table)}").fetchone()[0]
    except sqlite3.Error:
        n_rows = 0

    kind_desc = "custom Builder list" if table.startswith("cx_") else "POS data"
    lines = [f"TABLE {table} — {PURPOSE.get(table, kind_desc)}"]
    for c in cols:
        lines.append(f"- {c['name']} {c['type']}" + (" PRIMARY KEY" if c["pk"] else ""))
    fks = _fk_neighbors(conn, table)
    if fks:
        lines.append("Foreign keys: " + "; ".join(fks))
    if table.startswith("cx_"):
        lines.append("cx_* tables: f_<field> INTEGER columns may be Builder relations → bb_tables.id")
    if is_business_table:
        lines.append("Multi-tenant: this name is a TEMP view already restricted to the current business.")
    samples = {}
    for c in cols:
        if c["type"].upper() == "TEXT" and c["name"].lower() in {
            "status", "method", "reason", "category", "name", "ref_table", "short",
        }:
            vals = _sample_values(conn, table, c["name"])
            if vals:
                samples[c["name"]] = vals
    if samples:
        lines.append("Sample values: " + "; ".join(f"{k}: {v}" for k, v in samples.items()))
    lines.append(f"Approx rows in current business: {n_rows}")
    return {"kind": "table", "table": table, "text": "\n".join(lines)}


def joins_doc(conn: sqlite3.Connection) -> dict:
    available = set(list_tables(conn))
    lines = ["RELATIONSHIPS (use these to join):"]
    lines += [
        f"- {j}" for j in KNOWN_JOINS
        if all(part.split(".")[0].strip() in available for part in j.split("="))
    ]
    lines.append("- Every exposed name is a TEMP view; tenant filters are enforced below SQL generation.")
    lines.append("- Never schema-qualify tables or refer to main.<table>; use only the exposed names.")
    return {"kind": "joins", "table": "*", "text": "\n".join(lines)}


def business_tables(conn: sqlite3.Connection) -> set[str]:
    out = set()
    for t in list_tables(conn):
        if any(c["name"] == "business_id" for c in table_columns(conn, t)):
            out.add(t)
    return out


def build_docs(conn: sqlite3.Connection) -> list[dict]:
    bt = business_tables(conn)
    docs = [table_doc(conn, t, t in bt) for t in list_tables(conn)]
    docs.append(joins_doc(conn))
    return docs


def businesses(conn: sqlite3.Connection) -> list[dict]:
    """Return only businesses visible through the current scoped view."""
    try:
        rows = conn.execute("SELECT id, name, is_active FROM businesses ORDER BY id").fetchall()
        return [{"id": r["id"], "name": r["name"], "active": bool(r["is_active"])} for r in rows]
    except sqlite3.Error:
        return []

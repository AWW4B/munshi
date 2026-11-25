"""Per-original-line return accumulation without changing the core schema."""
from decimal import Decimal

from .money import number

ZERO = Decimal("0")


def ensure_return_ledger(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS app_return_items ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "return_sale_item_id INTEGER NOT NULL UNIQUE, "
        "original_sale_item_id INTEGER NOT NULL, qty REAL NOT NULL)")


def record_return_item(conn, return_sale_item_id, original_sale_item_id, qty):
    conn.execute(
        "INSERT INTO app_return_items(return_sale_item_id,original_sale_item_id,qty) "
        "VALUES(?,?,?)", (return_sale_item_id, original_sale_item_id, float(qty)))


def returned_quantities(conn, sale_id, original_items):
    """Return {original_sale_item_id: Decimal qty}, including legacy returns.

    New returns have an exact line mapping. Legacy return rows have no such
    mapping, so their quantities are distributed over matching original lines
    in stable id order after accounting for explicitly mapped quantities.
    """
    ensure_return_ledger(conn)
    result = {item["id"]: ZERO for item in original_items}
    for row in conn.execute(
            "SELECT a.original_sale_item_id,SUM(a.qty) qty FROM app_return_items a "
            "JOIN sale_items ri ON ri.id=a.return_sale_item_id "
            "JOIN sales rs ON rs.id=ri.sale_id "
            "WHERE rs.returned_for=? AND rs.status='returned' "
            "GROUP BY a.original_sale_item_id", (sale_id,)).fetchall():
        if row["original_sale_item_id"] in result:
            result[row["original_sale_item_id"]] = number(
                row["qty"], "Returned quantity", default=0)

    legacy = conn.execute(
        "SELECT ri.product_id,-SUM(ri.qty) qty FROM sale_items ri "
        "JOIN sales rs ON rs.id=ri.sale_id LEFT JOIN app_return_items a "
        "ON a.return_sale_item_id=ri.id WHERE rs.returned_for=? "
        "AND rs.status='returned' AND a.id IS NULL GROUP BY ri.product_id",
        (sale_id,)).fetchall()
    by_product = {}
    for item in original_items:
        by_product.setdefault(item["product_id"], []).append(item)
    for row in legacy:
        remaining = number(row["qty"], "Returned quantity", default=0)
        for item in by_product.get(row["product_id"], []):
            capacity = max(ZERO, number(item["qty"], "Sale quantity", default=0)
                           - result[item["id"]])
            applied = min(capacity, remaining)
            result[item["id"]] += applied
            remaining -= applied
            if remaining <= 0:
                break
    return result

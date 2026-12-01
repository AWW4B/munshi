"""Udhaar: what customers owe. The ledger is the record; ``customers.balance`` is its total.

A positive entry is money owed to the shop, a negative one reduces it (payment,
return or void). Callers hold a savepoint so a sale, its entry and the balance
change together or not at all.
"""
from decimal import Decimal

from fastapi import HTTPException

from ..db import shop_now
from .money import db_number, money, number

ZERO = Decimal("0")


def post(conn, business_id, customer_id, sale_id, entry_type, amount, user_id, note="", when=None):
    conn.execute(
        "INSERT INTO customer_ledger(business_id,customer_id,sale_id,entry_type,amount,note,"
        "user_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (business_id, customer_id, sale_id, entry_type, db_number(money(amount)), note,
         user_id, when or shop_now()))
    conn.execute(
        "UPDATE customers SET balance=ROUND(COALESCE(balance,0)+?,2), updated_at=? "
        "WHERE id=? AND business_id=?",
        (db_number(money(amount)), shop_now(), customer_id, business_id))


def sale_due(conn, sale) -> Decimal:
    """What is still owed on one sale."""
    if sale["customer_id"]:
        row = conn.execute("SELECT SUM(amount) AS due FROM customer_ledger WHERE sale_id=?",
                           (sale["id"],)).fetchone()
        if row["due"] is not None:
            return max(ZERO, money(Decimal(str(row["due"]))))
        return ZERO
    # a part-paid walk-in sale from before udhaar needed a customer
    return max(ZERO, money(number(sale["total"], "Sale total", default=0, signed=True)
                           - number(sale["paid"], "Paid amount", default=0, signed=True)))


def apply_to_sale(conn, business_id, sale, amount, method, reference, user_id, note=""):
    """Take money against one sale: payment row, sale totals and ledger together."""
    due = sale_due(conn, sale)
    if due <= 0:
        raise HTTPException(400, "This sale is already fully paid.")
    if amount > due:
        raise HTTPException(400, f"Payment exceeds the outstanding balance ({due}).")
    conn.execute("UPDATE sales SET paid=ROUND(COALESCE(paid,0)+?,2), status=? WHERE id=? AND business_id=?",
                 (db_number(amount), "completed" if amount == due else "partial", sale["id"], business_id))
    conn.execute("INSERT INTO payments(sale_id, method, amount, reference, created_at, user_id, business_id) "
                 "VALUES(?,?,?,?,?,?,?)", (sale["id"], method, db_number(amount), reference, shop_now(), user_id, business_id))
    if sale["customer_id"]:
        post(conn, business_id, sale["customer_id"], sale["id"], "payment", -amount, user_id, note)


def receive(conn, business_id, customer_id, amount, method, user_id, note=""):
    """A payment from a customer: settles their oldest unpaid sales first."""
    customer = conn.execute(
        "SELECT id, name, balance FROM customers WHERE id=? AND business_id=? AND is_archived=0",
        (customer_id, business_id)).fetchone()
    if not customer:
        raise HTTPException(404, "Customer not found.")
    # take the write lock before reading what is owed
    conn.execute("UPDATE customers SET balance=balance WHERE id=?", (customer_id,))
    balance = money(Decimal(str(conn.execute(
        "SELECT COALESCE(balance,0) AS b FROM customers WHERE id=?", (customer_id,)).fetchone()["b"])))
    if amount > balance:
        raise HTTPException(400, f"{customer['name']} owes {balance}. A larger payment cannot be recorded.")
    left = amount
    sales = conn.execute(
        "SELECT * FROM sales WHERE business_id=? AND customer_id=? AND status='partial' "
        "AND returned_for IS NULL ORDER BY id", (business_id, customer_id)).fetchall()
    for sale in sales:
        part = min(left, sale_due(conn, sale))
        if part > 0:
            apply_to_sale(conn, business_id, sale, part, method, "udhaar payment", user_id, note)
            left -= part
    if left > 0:  # owed but not tied to a sale
        post(conn, business_id, customer_id, None, "payment", -left, user_id, note)
        conn.execute("INSERT INTO payments(sale_id, method, amount, reference, created_at, user_id, business_id) "
                     "VALUES(NULL,?,?,?,?,?,?)", (method, db_number(left), "udhaar payment", shop_now(), user_id, business_id))
    return {"ok": True, "customer": customer["name"], "paid": db_number(amount),
            "balance": db_number(money(balance - amount))}


def backfill(conn) -> int:
    """One-time and repeat-safe: enter part-paid sales made before the ledger was used.
    To undo: delete entries of type 'opening' and subtract them from the balances."""
    rows = conn.execute(
        "SELECT s.id, s.business_id, s.customer_id, s.user_id, s.receipt_no, "
        "ROUND(s.total-s.paid,2) AS due FROM sales s WHERE s.status='partial' "
        "AND s.customer_id IS NOT NULL AND ROUND(s.total-s.paid,2)>0 "
        "AND NOT EXISTS (SELECT 1 FROM customer_ledger l WHERE l.sale_id=s.id)").fetchall()
    for row in rows:
        post(conn, row["business_id"], row["customer_id"], row["id"], "opening",
             Decimal(str(row["due"])), row["user_id"], f"carried over from {row['receipt_no']}")
    return len(rows)

"""Where money moved. Each payment is recorded once, where it happens (sales payments,
expenses, supplier payments, other income, purchases, drawer moves); this module reads
them all together for the cash drawer and the cash-flow report.
"""
import json
from decimal import Decimal

from fastapi import HTTPException

from ..db import get_setting, shop_now
from .money import db_number, money

METHODS = ["cash", "card", "bank", "wallet", "jazzcash", "easypaisa"]
DEFAULT = ["cash", "card", "bank", "wallet"]


def enabled_methods(conn, business_id: int) -> list:
    try:
        saved = json.loads(get_setting(conn, f"tenant:{business_id}:payment_methods", "") or "[]")
    except ValueError:
        saved = []
    return [m for m in METHODS if m in saved] or DEFAULT


def method(conn, business_id: int, wanted) -> str:
    name = str(wanted or "cash")
    if name not in enabled_methods(conn, business_id):
        raise HTTPException(400, f"'{name}' is not an accepted payment method.")
    return name


def record(conn, business_id, user_id, kind, amount, method_name, ref_id=None, note=""):
    """A movement that has no table of its own. Positive is money in."""
    conn.execute(
        "INSERT INTO cash_moves(business_id, user_id, kind, amount, method, ref_id, note, created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (business_id, user_id, kind, db_number(money(amount)), method_name, ref_id, note, shop_now()))


# Every source as (kind, method, signed amount, user, when). Reversals of expenses and income
# are dated like their originals, which is also when their money is counted.
_SOURCES = (
    # what customers paid; change handed back comes off the cash of that sale
    "SELECT CASE WHEN p.amount<0 THEN 'customer refunds' ELSE 'sales and udhaar received' END AS kind, p.method AS method, "
    "p.amount AS amount, COALESCE(p.user_id, s.user_id) AS user_id, p.created_at AS at FROM payments p "
    "LEFT JOIN sales s ON s.id=p.sale_id WHERE COALESCE(p.business_id, s.business_id)=? AND p.created_at BETWEEN ? AND ?",
    "SELECT 'change given', 'cash', -s.change_due, s.user_id, s.created_at FROM sales s "
    "WHERE s.business_id=? AND s.created_at BETWEEN ? AND ? AND s.change_due>0",
    "SELECT 'expenses', COALESCE(e.method,'cash'), -e.amount, e.user_id, e.created_at FROM expenses e "
    "WHERE e.business_id=? AND e.created_at BETWEEN ? AND ?",
    "SELECT 'other income', i.method, i.amount, i.user_id, i.created_at FROM other_income i "
    "WHERE i.business_id=? AND i.created_at BETWEEN ? AND ?",
    "SELECT 'paid to suppliers', COALESCE(l.method,'cash'), l.amount, l.user_id, l.created_at FROM supplier_ledger l "
    "WHERE l.business_id=? AND l.created_at BETWEEN ? AND ? AND l.entry_type='payment'",
    "SELECT m.kind, m.method, m.amount, m.user_id, m.created_at FROM cash_moves m "
    "WHERE m.business_id=? AND m.created_at BETWEEN ? AND ?",
)


def movements(conn, business_id: int, start: str, end: str) -> list:
    found = []
    for query in _SOURCES:
        for row in conn.execute(query, (business_id, start, end)).fetchall():
            values = list(dict(row).values())
            found.append(dict(zip(("kind", "method", "amount", "user_id", "at"), values)))
    return found


def drawer(conn, shift, until: str | None = None) -> dict:
    """What should be in this person's drawer: the starting cash plus their cash movements."""
    moves = [m for m in movements(conn, shift["business_id"], shift["opened_at"], until or shop_now())
             if m["method"] == "cash" and m["user_id"] == shift["user_id"]]
    totals = {}
    for move in moves:
        totals[move["kind"]] = totals.get(move["kind"], Decimal("0")) + Decimal(str(move["amount"]))
    expected = Decimal(str(shift["opening_float"] or 0)) + sum(totals.values(), Decimal("0"))
    return {"expected": db_number(money(expected)),
            "moves": [{"kind": k, "amount": db_number(money(v))} for k, v in sorted(totals.items())]}

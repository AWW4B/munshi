"""What each role sees at a glance. One source for the desktop, the phone and (later) the web."""
from decimal import Decimal

from ..db import get_setting, shop_now
from ..security import role_of
from . import cash
from .money import db_number, money

SOLD = "status IN ('completed','partial','returned') AND business_id=?"


def cards(conn, user, business: int) -> dict:
    """Staff get their own shift and sales; only the Owner gets the shop's money and profit."""
    from ..routers import reports  # the same figures as the Reports screen

    owner = role_of(user) == "owner"
    today = shop_now()[:10]
    mine, who = ("", ()) if owner else (" AND user_id=?", (user["id"],))
    sold = conn.execute(f"SELECT COALESCE(SUM(total),0) t, COUNT(*) c FROM sales WHERE {SOLD}{mine} AND created_at LIKE ?",
                        (business, *who, today + "%")).fetchone()
    recent = conn.execute(
        "SELECT s.id, s.receipt_no, s.total, s.created_at, c.name AS customer FROM sales s "
        "LEFT JOIN customers c ON c.id=s.customer_id WHERE s.business_id=?" + ("" if owner else " AND s.user_id=?")
        + " ORDER BY s.id DESC LIMIT 8", (business, *who)).fetchall()
    low = conn.execute(
        "SELECT id, name, stock_qty, min_stock FROM products WHERE is_archived=0 AND business_id=? AND min_stock>0 "
        "AND stock_qty<=min_stock ORDER BY stock_qty LIMIT 10", (business,)).fetchall()
    open_shifts = conn.execute("SELECT * FROM shifts WHERE business_id=? AND status='open'", (business,)).fetchall()
    own = next((s for s in open_shifts if s["user_id"] == user["id"]), None)
    held = conn.execute("SELECT COUNT(*) c FROM held_sales WHERE business_id=?", (business,)).fetchone()["c"]
    result = {
        "role": role_of(user), "sales_today": sold["t"], "count_today": sold["c"], "held_sales": held,
        "shift": {"opened_at": own["opened_at"], "expected": cash.drawer(conn, own)["expected"]} if own else None,
        "low_stock": [dict(r) for r in low], "recent_sales": [dict(r) for r in recent],
    }
    if not owner:
        return result
    month = conn.execute(f"SELECT COALESCE(SUM(total),0) t FROM sales WHERE {SOLD} AND created_at LIKE ?",
                         (business, today[:7] + "%")).fetchone()["t"]
    payables = conn.execute("SELECT COALESCE(SUM(balance),0) t FROM suppliers WHERE business_id=? AND balance>0",
                            (business,)).fetchone()["t"]
    drawers = sum((Decimal(str(cash.drawer(conn, s)["expected"])) for s in open_shifts), Decimal("0"))
    backup = conn.execute("SELECT created_at FROM backups ORDER BY id DESC LIMIT 1").fetchone()
    phones = 0
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='paired_devices'").fetchone():
        phones = conn.execute("SELECT COUNT(*) c FROM paired_devices WHERE business_id=? AND revoked_at IS NULL",
                              (business,)).fetchone()["c"]
    result.update(
        sales_month=month, profit_today=reports.summary(from_d=today, to_d=today, user=user, conn=conn)["net_profit"],
        expected_cash=db_number(money(drawers)), open_shifts=len(open_shifts),
        receivables=reports.outstanding(user=user, conn=conn)["total_outstanding"],
        payables=db_number(money(Decimal(str(payables)))), phones=phones,
        last_backup=backup["created_at"] if backup else None,
        currency=(get_setting(conn, f"tenant:{business}:currency", "") or get_setting(conn, "currency", "Rs.")).strip())
    return result

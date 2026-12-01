"""What each role sees at a glance. One source for the desktop, the phone and (later) the web."""
import datetime as dt
from decimal import Decimal

from ..db import get_setting, shop_now
from ..security import role_of
from . import cash
from .money import db_number, money

SOLD = "status IN ('completed','partial','returned') AND business_id=?"
# One low-stock rule everywhere: out at zero or below; low once a minimum is set and reached.
LOW = "(stock_qty<=0 OR (min_stock>0 AND stock_qty<=min_stock))"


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
        "SELECT id, name, stock_qty, min_stock FROM products WHERE is_archived=0 AND business_id=? "
        f"AND {LOW} ORDER BY stock_qty, name LIMIT 10", (business,)).fetchall()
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
    since = lambda days: (dt.date.fromisoformat(today) - dt.timedelta(days=days)).isoformat()
    result.update(_context(conn, business, today, since(14)))
    result["profit_30"] = {k: v for k, v in reports.summary(from_d=since(29), to_d=today, user=user, conn=conn).items()
                           if k in ("gross_profit", "other_income", "expenses", "net_profit")}
    owed = reports.outstanding(user=user, conn=conn)
    result.update(
        sales_month=month, profit_today=reports.summary(from_d=today, to_d=today, user=user, conn=conn)["net_profit"],
        owed_bills=len(owed["items"]), drawer_since=min((s["opened_at"] for s in open_shifts), default=None),
        expected_cash=db_number(money(drawers)), open_shifts=len(open_shifts),
        receivables=owed["total_outstanding"],
        payables=db_number(money(Decimal(str(payables)))), phones=phones,
        last_backup=backup["created_at"] if backup else None,
        currency=(get_setting(conn, f"tenant:{business}:currency", "") or get_setting(conn, "currency", "Rs.")).strip())
    return result


def _context(conn, business: int, today: str, from_day: str) -> dict:
    """What makes the figures readable: a usual day, who is owed, what is on the way, today's biggest cost."""
    days = conn.execute(
        f"SELECT substr(created_at,1,10) d, SUM(total) t FROM sales WHERE {SOLD} AND created_at>=? AND created_at<? "
        "GROUP BY substr(created_at,1,10) HAVING SUM(total)>0 ORDER BY d", (business, from_day, today)).fetchall()
    usual = None
    if days:
        average = sum((Decimal(str(r["t"])) for r in days), Decimal("0")) / len(days)
        usual = {"average": db_number(money(average)), "days": len(days), "from": days[0]["d"], "to": days[-1]["d"]}
    suppliers = conn.execute("SELECT name FROM suppliers WHERE business_id=? AND balance>0 ORDER BY balance DESC",
                             (business,)).fetchall()
    orders = conn.execute(
        "SELECT o.id, s.name supplier, SUM(i.qty) ordered, SUM(i.received) received FROM purchase_orders o "
        "JOIN purchase_order_items i ON i.order_id=o.id LEFT JOIN suppliers s ON s.id=o.supplier_id "
        "WHERE o.business_id=? AND o.status IN ('open','partial') GROUP BY o.id, s.name ORDER BY o.id LIMIT 3",
        (business,)).fetchall()
    cost = conn.execute("SELECT category, amount FROM expenses WHERE business_id=? AND created_at LIKE ? "
                        "ORDER BY amount DESC LIMIT 1", (business, today + "%")).fetchone()
    return {"usual_day": usual, "owed_suppliers": [r["name"] for r in suppliers],
            "waiting_orders": [dict(r) for r in orders],
            "today_cost": dict(cost) if cost and cost["amount"] > 0 else None}

"""Reports & accounting.

- Core reports: sales by day/month, top products, expenses by category,
  stock value, and a P&L-style summary (net revenue - cost - expenses).

New sale lines store immutable unit-cost snapshots. Legacy rows retain a
current-product-cost fallback because their historical cost cannot be inferred
safely after later purchases.
- Custom reports: aggregate any Business Builder list (count + sums/averages
  of its numeric fields, grouped by one of its fields).
"""
from fastapi import APIRouter, Depends, HTTPException

from ..db import get_db
from ..routers.deps import current_user, biz_id
from ..security import role_of
from ..services import dashboard
from ..builder import BuilderError, table_row, fields_for, field_dict

router = APIRouter(prefix="/api/reports", tags=["reports"])


def staff_only(user=Depends(current_user)):
    if role_of(user) not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Reports are available to managers and "
                                 "the owner only.")
    return user


def _range(from_d: str, to_d: str):
    """Inclusive created_at bounds. Dates are stored as 'YYYY-MM-DD HH:MM:SS'
    text, so plain string comparison is correct and portable."""
    start = (from_d or "0000-01-01")[:10] + " 00:00:00"
    end = (to_d or "9999-12-31")[:10] + " 23:59:59"
    return start, end


def _check_dates(from_d, to_d):
    if (from_d and len(from_d) < 10) or (to_d and len(to_d) < 10):
        raise HTTPException(400, "Dates must look like YYYY-MM-DD.")


# ---------------- Summary (accounting view) ----------------
@router.get("/summary")
def summary(from_d: str = "", to_d: str = "",
            user=Depends(staff_only), conn=Depends(get_db)):
    _check_dates(from_d, to_d)
    start, end = _range(from_d, to_d)
    sales = conn.execute(
        "SELECT COALESCE(SUM(total),0) revenue, COALESCE(SUM(tax),0) tax, "
        "COALESCE(SUM(discount),0) discount, COUNT(*) orders FROM sales "
        "WHERE status IN ('completed','partial','returned') AND business_id=? AND created_at "
        "BETWEEN ? AND ?",
        (biz_id(user), start, end)).fetchone()
    cogs = conn.execute(
        "SELECT COALESCE(SUM(si.qty * COALESCE(si.unit_cost,p.cost_price,0)),0) c "
        "FROM sale_items si JOIN sales s ON s.id=si.sale_id "
        "LEFT JOIN products p ON p.id=si.product_id "
        "WHERE s.status IN ('completed','partial','returned') AND s.business_id=? AND s.created_at "
        "BETWEEN ? AND ?", (biz_id(user), start, end)).fetchone()
    expenses = conn.execute(
        "SELECT COALESCE(SUM(amount),0) e FROM expenses "
        "WHERE business_id=? AND created_at BETWEEN ? AND ?",
        (biz_id(user), start, end)).fetchone()
    revenue, cogs_v, expenses_v = (sales["revenue"], cogs["c"],
                                   expenses["e"])
    income = conn.execute("SELECT COALESCE(SUM(amount),0) i FROM other_income WHERE business_id=? "
                          "AND created_at BETWEEN ? AND ?", (biz_id(user), start, end)).fetchone()["i"]
    return {
        "from": from_d or "beginning", "to": to_d or "today",
        "orders": sales["orders"],
        "revenue": revenue, "tax": sales["tax"],
        "discount": sales["discount"], "cost_of_goods": cogs_v,
        "expenses": expenses_v,
        "other_income": income,
        "gross_profit": revenue - sales["tax"] - cogs_v,
        "net_profit": revenue - sales["tax"] - cogs_v + income - expenses_v,
    }


# ---------------- Sales over time ----------------
@router.get("/sales")
def sales_report(from_d: str = "", to_d: str = "", group: str = "day",
                 user=Depends(staff_only), conn=Depends(get_db)):
    _check_dates(from_d, to_d)
    start, end = _range(from_d, to_d)
    width = 7 if group == "month" else 10
    rows = conn.execute(
        f"SELECT SUBSTR(created_at,1,{width}) period, COUNT(*) orders, "
        "COALESCE(SUM(total),0) revenue, COALESCE(SUM(tax),0) tax, "
        "COALESCE(SUM(discount),0) discount "
        "FROM sales WHERE status IN ('completed','partial','returned') AND business_id=? AND "
        "created_at BETWEEN ? AND ? "
        f"GROUP BY SUBSTR(created_at,1,{width}) ORDER BY period",
        (biz_id(user), start, end)).fetchall()
    return {"items": [dict(r) for r in rows]}


# ---------------- Top products ----------------
@router.get("/sales/by-product")
def by_product(from_d: str = "", to_d: str = "", limit: int = 50, sort: str = "revenue",
               user=Depends(staff_only), conn=Depends(get_db)):
    _check_dates(from_d, to_d)
    start, end = _range(from_d, to_d)
    limit = min(max(limit, 1), 200)
    rows = conn.execute(
        "SELECT si.product_id id, si.name_snapshot name, "
        "COALESCE(SUM(si.qty),0) qty, COALESCE(SUM(si.total),0) revenue, "
        "COALESCE(SUM(si.qty * COALESCE(si.unit_cost,p.cost_price,0)),0) cost, "
        "COALESCE(SUM(si.total - COALESCE(si.tax,0)),0) - "
        "COALESCE(SUM(si.qty * COALESCE(si.unit_cost,p.cost_price,0)),0) profit "
        "FROM sale_items si "
        "JOIN sales s ON s.id=si.sale_id AND s.status IN ('completed','partial','returned') "
        "AND s.business_id=? AND s.created_at BETWEEN ? AND ? "
        "LEFT JOIN products p ON p.id=si.product_id "
        "GROUP BY si.product_id, si.name_snapshot "
        f"ORDER BY {sort if sort in ('revenue', 'qty', 'profit') else 'revenue'} DESC LIMIT ?",
        (biz_id(user), start, end, limit)).fetchall()
    return {"items": [dict(r) for r in rows]}


# ---------------- Expenses ----------------
@router.get("/expenses")
def expenses_report(from_d: str = "", to_d: str = "",
                    user=Depends(staff_only), conn=Depends(get_db)):
    _check_dates(from_d, to_d)
    start, end = _range(from_d, to_d)
    total = conn.execute(
        "SELECT COALESCE(SUM(amount),0) t, COUNT(*) c FROM expenses "
        "WHERE business_id=? AND created_at BETWEEN ? AND ?",
        (biz_id(user), start, end)).fetchone()
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(category,''),'Uncategorised') category, "
        "COUNT(*) c, COALESCE(SUM(amount),0) total FROM expenses "
        "WHERE business_id=? AND created_at BETWEEN ? AND ? "
        "GROUP BY category ORDER BY total DESC",
        (biz_id(user), start, end)).fetchall()
    return {"total": total["t"], "count": total["c"],
            "items": [dict(r) for r in rows]}


# ---------------- Stock ----------------
@router.get("/stock")
def stock_report(user=Depends(staff_only), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT id, name, sku, stock_qty, min_stock, cost_price, sale_price, "
        "(stock_qty * cost_price) stock_value, "
        f"CASE WHEN {dashboard.LOW} THEN 1 ELSE 0 END low "
        "FROM products WHERE is_archived=0 AND business_id=? ORDER BY name",
        (biz_id(user),)).fetchall()
    items = [dict(r) for r in rows]
    return {"items": items,
            "total_value": sum(i["stock_value"] or 0 for i in items),
            "low_count": sum(1 for i in items if i["low"])}


# ---------------- Outstanding balances (accounts receivable) ----------------
@router.get("/outstanding")
def outstanding(user=Depends(staff_only), conn=Depends(get_db)):
    """Sales not fully paid yet (partial payments leave a balance).
    Return sales (negative totals) are excluded."""
    # The ledger knows about returns against udhaar; walk-in leftovers have no ledger.
    due = ("CASE WHEN s.customer_id IS NULL THEN s.total-s.paid ELSE "
           "COALESCE((SELECT SUM(l.amount) FROM customer_ledger l WHERE l.sale_id=s.id),0) END")
    where = ("FROM sales s WHERE s.business_id=? AND s.status='partial' "
             f"AND s.returned_for IS NULL AND ({due})>0.004")
    totals = conn.execute(
        f"SELECT COALESCE(SUM({due}),0) total,COUNT(*) count " + where,
        (biz_id(user),)).fetchone()
    rows = conn.execute(
        "SELECT s.id, s.receipt_no, s.total, s.paid, s.created_at, "
        f"c.name AS customer_name,({due}) AS balance "
        "FROM sales s LEFT JOIN customers c ON c.id=s.customer_id "
        + where.removeprefix("FROM sales s ") +
        " ORDER BY s.created_at DESC LIMIT 500", (biz_id(user),)).fetchall()
    return {"items": [dict(r) for r in rows],
            "total_outstanding": round(totals["total"], 2),
            "count": totals["count"]}


# ---------------- Custom-table report ----------------
@router.get("/custom/{tname}")
def custom_report(tname: str, from_d: str = "", to_d: str = "", group: str = "",
                  user=Depends(staff_only), conn=Depends(get_db)):
    _check_dates(from_d, to_d)
    try:
        t = table_row(conn, tname)
    except BuilderError:
        raise HTTPException(404, "List not found")
    if (t["business_id"] or 1) != biz_id(user):
        raise HTTPException(404, "List not found")
    fields = [field_dict(f) for f in fields_for(conn, t["id"])]
    by_col = {f["col_name"]: f for f in fields}
    numeric = [f for f in fields if f["ftype"] in
               ("number", "decimal", "currency", "percentage", "calculated")]
    start, end = _range(from_d, to_d)
    params = [start, end]

    group_field = by_col.get(group) if group else None
    if group and not group_field:
        raise HTTPException(400, f"'{group}' is not a field of this list.")
    gsel = f'"{group_field["col_name"]}"' if group_field else "NULL"

    def _label(v):
        if v in (None, ""):
            return "(empty)"
        if group_field and group_field["ftype"] == "relation":
            st = group_field["settings"] or {}
            target = st.get("target") or ""
            try:
                if target.startswith("cx_"):
                    tt = table_row(conn, target)
                    df = conn.execute(
                        "SELECT col_name FROM bb_fields WHERE id=?",
                        (tt["display_field_id"],)).fetchone()
                    if df:
                        r = conn.execute(
                            f'SELECT "{df["col_name"]}" v FROM "{tt["tname"]}" '
                            "WHERE id=?", (v,)).fetchone()
                        if r:
                            return str(r["v"])
                elif target in ("products", "customers", "suppliers"):
                    r = conn.execute(
                        f"SELECT name v FROM {target} WHERE id=?",
                        (v,)).fetchone()
                    if r:
                        return r["v"]
            except BuilderError:
                pass
        return str(v)

    sel_parts = [f"{gsel} AS grp", "COUNT(*) c"]
    for f in numeric:
        sel_parts.append(
            f'COALESCE(SUM("{f["col_name"]}"),0) AS sum_{f["col_name"]}')
        sel_parts.append(
            f'COALESCE(AVG("{f["col_name"]}"),0) AS avg_{f["col_name"]}')
    rows = conn.execute(
        f'SELECT {", ".join(sel_parts)} FROM "{t["tname"]}" '
        "WHERE created_at BETWEEN ? AND ? "
        f"GROUP BY {gsel} ORDER BY c DESC LIMIT 200", params).fetchall()
    items = []
    for r in rows:
        out = {"group": _label(r["grp"]), "count": r["c"]}
        for f in numeric:
            out[f"sum_{f['col_name']}"] = r[f"sum_{f['col_name']}"]
            out[f"avg_{f['col_name']}"] = round(r[f"avg_{f['col_name']}"] or 0, 2)
        items.append(out)
    return {"table": {"name": t["name"], "tname": t["tname"]},
            "grouped_by": group_field["name"] if group_field else None,
            "numeric_fields": [{"name": f["name"], "col": f["col_name"]}
                               for f in numeric],
            "items": items}

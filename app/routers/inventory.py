"""Stock: adjustments, movement history, purchases (stock in)."""
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, Header, HTTPException

from ..db import get_db, shop_now
from ..services import cash, suppliers
from .. import audit
from ..routers.deps import current_user, biz_id
from ..security import role_of
from ..services.money import db_number, money, number
from ..services.operations import (begin_idempotent, finish_idempotent,
                                   request_key, savepoint)

router = APIRouter(tags=["inventory"])
ZERO = Decimal("0")


def _manager(user):
    role = user.get("role") or role_of(user)
    if role not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Manager or owner permission is required.")


@router.post("/api/stock/adjust")
def adjust(payload: dict = Body(...), user=Depends(current_user),
           conn=Depends(get_db)):
    _manager(user)
    pid = payload.get("product_id")
    qty = number(payload.get("qty"), "Adjustment quantity", default=0, signed=True)
    # Adjustments are signed by design, unlike financial amount inputs.
    if qty == 0:
        raise HTTPException(400, "Choose a product and a non-zero quantity.")
    reason = (payload.get("reason") or "adjustment").strip() or "adjustment"
    biz = biz_id(user)
    if not pid:
        raise HTTPException(400, "Choose a product and a non-zero quantity.")
    key = request_key(payload)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], "adjust", key, payload)
        if replay is not None:
            return replay
        prod = conn.execute("SELECT * FROM products WHERE id=? AND business_id=?",
                            (pid, biz)).fetchone()
        if not prod:
            raise HTTPException(404, "Product not found")
        if qty < 0:
            updated = conn.execute(
                "UPDATE products SET stock_qty=stock_qty+?,updated_at=? "
                "WHERE id=? AND business_id=? AND COALESCE(stock_qty,0)>=?",
                (db_number(qty), shop_now(), pid, biz, db_number(-qty)))
        else:
            updated = conn.execute(
                "UPDATE products SET stock_qty=stock_qty+?,updated_at=? "
                "WHERE id=? AND business_id=?",
                (db_number(qty), shop_now(), pid, biz))
        if not updated.rowcount:
            raise HTTPException(400, f"Adjustment would take '{prod['name']}' "
                                     f"below zero (current {prod['stock_qty']}).")
        new_qty = conn.execute("SELECT stock_qty FROM products WHERE id=?",
                               (pid,)).fetchone()["stock_qty"]
        conn.execute(
            "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
            "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
            (pid, db_number(qty), reason, "adjustments", None, user["id"], shop_now()))
        audit.log(conn, user["id"], "adjust", "stock", pid,
                  {"from": prod["stock_qty"], "to": new_qty, "reason": reason})
        response = {"ok": True, "stock_qty": new_qty}
        finish_idempotent(conn, biz, user["id"], "adjust", key, response)
    return response


@router.get("/api/stock/movements")
def movements(product_id: int = 0, page: int = 1, page_size: int = 50,
              user=Depends(current_user), conn=Depends(get_db)):
    page_size = min(max(page_size, 1), 500)
    where, params = ["p.business_id=?"], [biz_id(user)]
    if product_id:
        where.append("m.product_id=?")
        params.append(product_id)
    wsql = " AND ".join(where)
    rows = conn.execute(
        f"SELECT m.*, p.name AS product_name, u.display_name AS user_name, s.receipt_no "
        f"FROM stock_movements m LEFT JOIN products p ON p.id=m.product_id "
        f"LEFT JOIN users u ON u.id=m.user_id "
        f"LEFT JOIN sales s ON m.ref_table='sales' AND s.id=m.ref_id WHERE {wsql} "
        f"ORDER BY m.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.get("/api/purchases")
def list_purchases(page: int = 1, page_size: int = 25,
                   user=Depends(current_user), conn=Depends(get_db)):
    _manager(user)
    page = max(page, 1)
    page_size = min(max(page_size, 1), 200)
    rows = conn.execute(
        "SELECT pu.*, s.name AS supplier_name, u.display_name AS user_name "
        "FROM purchases pu LEFT JOIN suppliers s ON s.id=pu.supplier_id "
        "LEFT JOIN users u ON u.id=pu.user_id WHERE pu.business_id=? "
        "ORDER BY pu.id DESC LIMIT ? OFFSET ?",
        (biz_id(user), page_size, (page - 1) * page_size)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/api/purchases")
def create_purchase(payload: dict = Body(...), user=Depends(current_user),
                    conn=Depends(get_db), idempotency_key: str = Header(
                        default="", alias="Idempotency-Key")):
    _manager(user)
    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        raise HTTPException(400, "Add at least one item.")
    biz = biz_id(user)
    key = request_key(payload, idempotency_key)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], "purchase", key, payload)
        if replay is not None:
            return replay
        supplier_id = payload.get("supplier_id")
        if supplier_id not in (None, ""):
            supplier = conn.execute(
                "SELECT id FROM suppliers WHERE id=? AND business_id=? AND is_archived=0",
                (supplier_id, biz)).fetchone()
            if not supplier:
                raise HTTPException(400, "Supplier not found for this business.")
        else:
            supplier_id = None
        cur = conn.execute(
            "INSERT INTO purchases(supplier_id, ref, total, note, user_id, "
            "business_id, created_at) VALUES(?,?,?,?,?,?,?)",
            (supplier_id, payload.get("ref") or "", 0,
             payload.get("note") or "", user["id"], biz, shop_now()))
        purchase_id = cur.lastrowid
        total = ZERO
        for item in items:
            if not isinstance(item, dict):
                raise HTTPException(400, "Each purchase item must be an object.")
            prod = conn.execute(
                "SELECT * FROM products WHERE id=? AND business_id=?",
                (item.get("product_id"), biz)).fetchone()
            if not prod:
                raise HTTPException(400, f"Product #{item.get('product_id')} "
                                         "not found.")
            qty = number(item.get("qty"), "Quantity", positive=True, default=0)
            cost = number(item.get("cost_price") if item.get("cost_price") is not None
                          else prod["cost_price"], "Cost price", default=0)
            line_total = money(qty * cost)
            total += line_total
            conn.execute(
                "INSERT INTO purchase_items(purchase_id, product_id, qty, "
                "cost_price, total) VALUES(?,?,?,?,?)",
                (purchase_id, prod["id"], db_number(qty), db_number(cost),
                 db_number(line_total)))
            # weighted average cost: what is on the shelf at its old cost, plus what arrived at its price
            held = max(ZERO, Decimal(str(prod["stock_qty"] or 0)))
            average = ((held * Decimal(str(prod["cost_price"] or 0)) + qty * cost) / (held + qty)).quantize(Decimal("0.0001"))
            conn.execute(
                "UPDATE products SET stock_qty=stock_qty+?,cost_price=?,updated_at=? "
                "WHERE id=? AND business_id=?",
                (db_number(qty), db_number(average), shop_now(), prod["id"], biz))
            conn.execute(
                "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
                "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (prod["id"], db_number(qty), "purchase", "purchases", purchase_id,
                 user["id"], shop_now()))
        total = money(total)
        # paid now (everything unless said otherwise); the rest is owed to the supplier
        paid = total if payload.get("paid") in (None, "") else money(number(payload.get("paid"), "Paid now", default=0))
        if paid > total:
            raise HTTPException(400, "Paid now cannot be more than the total.")
        if paid < total and not supplier_id:
            raise HTTPException(400, "Choose the supplier you owe the rest to.")
        conn.execute("UPDATE purchases SET total=?, paid=? WHERE id=?",
                     (db_number(total), db_number(paid), purchase_id))
        if paid > 0:
            cash.record(conn, biz, user["id"], "purchases paid", -paid,
                        cash.method(conn, biz, payload.get("method")), purchase_id)
        if paid < total:
            suppliers.post(conn, biz, supplier_id, purchase_id, "purchase", total - paid, user["id"],
                           payload.get("ref") or "")
        audit.log(conn, user["id"], "create", "purchase", purchase_id,
                  {"total": db_number(total)})
        response = {"ok": True, "id": purchase_id, "total": db_number(total)}
        finish_idempotent(conn, biz, user["id"], "purchase", key, response)
        return response

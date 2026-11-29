"""Held sales, payment methods, money owed to suppliers, purchase returns and orders,
other income, the cash drawer and the cash-flow report.

Money rules: every change and its ledger entry happen together (one savepoint), a request
carrying an Idempotency-Key is done once, and nothing recorded is edited or deleted.
"""
import json
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, Header, HTTPException

from .. import audit
from ..db import get_db, get_setting, set_setting, shop_now
from ..security import role_of
from ..services import cash, suppliers
from ..services.money import db_number, money, number
from ..services.operations import begin_idempotent, finish_idempotent, request_key, savepoint
from .deps import biz_id, current_user, owner_only
from .inventory import create_purchase

router = APIRouter(prefix="/api", tags=["trade"])
ZERO = Decimal("0")


def _staff(user=Depends(current_user)):
    if role_of(user) not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Manager or owner permission is required.")
    return user


def _dates(from_d: str, to_d: str):
    return (from_d or "0000-01-01")[:10] + " 00:00:00", (to_d or "9999-12-31")[:10] + " 23:59:59"


def _once(conn, user, operation, payload, header, work):
    """Run ``work`` inside a savepoint; a repeated Idempotency-Key replays the first answer."""
    key = request_key(payload, header)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz_id(user), user["id"], operation, key, payload)
        if replay is not None:
            return replay
        response = work()
        finish_idempotent(conn, biz_id(user), user["id"], operation, key, response)
        return response


# ---------------------------------------------------------------- payment methods
@router.get("/payment-methods")
def payment_methods(user=Depends(current_user), conn=Depends(get_db)):
    return {"enabled": cash.enabled_methods(conn, biz_id(user)), "all": cash.METHODS}


@router.post("/payment-methods")
def set_payment_methods(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    wanted = [m for m in cash.METHODS if m in (payload.get("enabled") or [])]
    if "cash" not in wanted:
        raise HTTPException(400, "Cash cannot be switched off.")
    set_setting(conn, f"tenant:{biz_id(user)}:payment_methods", json.dumps(wanted))
    audit.log(conn, user["id"], "update", "payment methods", None, {"enabled": wanted}, business_id=biz_id(user))
    return payment_methods(user, conn)


# ---------------------------------------------------------------- held sales
@router.get("/held-sales")
def held_sales(user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT h.id, h.label, h.cart, h.created_at, u.username FROM held_sales h LEFT JOIN users u ON u.id=h.user_id "
        "WHERE h.business_id=? ORDER BY h.id DESC LIMIT 100", (biz_id(user),)).fetchall()
    return {"items": [{**dict(r), "cart": json.loads(r["cart"])} for r in rows]}


@router.post("/held-sales")
def hold_sale(payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db),
              idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    cart = payload.get("cart")
    text = json.dumps(cart)
    if not isinstance(cart, dict) or not cart.get("lines") or len(text) > 100_000:
        raise HTTPException(400, "There is nothing to hold.")

    def work():
        new = conn.execute(
            "INSERT INTO held_sales(business_id, user_id, label, cart, created_at) VALUES(?,?,?,?,?)",
            (biz_id(user), user["id"], str(payload.get("label") or "")[:80], text, shop_now())).lastrowid
        return {"ok": True, "id": new}

    return _once(conn, user, "hold", payload, idempotency_key, work)


@router.delete("/held-sales/{held_id}")
def take_held(held_id: int, user=Depends(current_user), conn=Depends(get_db)):
    """Resume or discard: the cart is handed back once and leaves the list."""
    with savepoint(conn):
        row = conn.execute("SELECT * FROM held_sales WHERE id=? AND business_id=?", (held_id, biz_id(user))).fetchone()
        if not row or not conn.execute("DELETE FROM held_sales WHERE id=?", (held_id,)).rowcount:
            raise HTTPException(404, "That held sale is no longer there.")
    return {"cart": json.loads(row["cart"]), "label": row["label"]}


# ---------------------------------------------------------------- suppliers
@router.get("/suppliers/{supplier_id}/ledger")
def supplier_ledger(supplier_id: int, user=Depends(_staff), conn=Depends(get_db)):
    supplier = suppliers.find(conn, biz_id(user), supplier_id)
    entries = [dict(r) for r in conn.execute(
        "SELECT l.*, u.username FROM supplier_ledger l LEFT JOIN users u ON u.id=l.user_id "
        "WHERE l.business_id=? AND l.supplier_id=? ORDER BY l.id", (biz_id(user), supplier_id)).fetchall()]
    running = ZERO
    for entry in entries:
        running += money(Decimal(str(entry["amount"])))
        entry["balance"] = db_number(running)
    return {"supplier": supplier, "entries": entries[-200:]}


@router.post("/suppliers/{supplier_id}/payments")
def pay_supplier(supplier_id: int, payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db),
                 idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    amount = money(number(payload.get("amount"), "Amount", positive=True, default=0))
    method = cash.method(conn, biz_id(user), payload.get("method"))
    reference = str(payload.get("reference") or "")[:120]

    def work():
        supplier = suppliers.find(conn, biz_id(user), supplier_id, lock=True)
        owed = money(Decimal(str(supplier["balance"] or 0)))
        if amount > owed:
            raise HTTPException(400, f"You owe {supplier['name']} {owed}. A larger payment cannot be recorded.")
        suppliers.post(conn, biz_id(user), supplier_id, None, "payment", -amount, user["id"], reference, method)
        audit.log(conn, user["id"], "create", "supplier payment", supplier_id,
                  {"amount": db_number(amount), "method": method}, business_id=biz_id(user))
        return {"ok": True, "paid": db_number(amount), "balance": db_number(owed - amount)}

    return _once(conn, user, f"supplier-payment:{supplier_id}", payload, idempotency_key, work)


# ---------------------------------------------------------------- purchases: lines and returns
@router.get("/purchases/{purchase_id}")
def purchase(purchase_id: int, user=Depends(_staff), conn=Depends(get_db)):
    row = conn.execute(
        "SELECT pu.*, s.name AS supplier_name FROM purchases pu LEFT JOIN suppliers s ON s.id=pu.supplier_id "
        "WHERE pu.id=? AND pu.business_id=?", (purchase_id, biz_id(user))).fetchone()
    if not row:
        raise HTTPException(404, "Purchase not found.")
    lines = [dict(r) for r in conn.execute(
        "SELECT i.*, p.name AS product_name, COALESCE((SELECT SUM(r.qty) FROM purchase_returns r "
        "WHERE r.purchase_item_id=i.id),0) AS returned FROM purchase_items i LEFT JOIN products p ON p.id=i.product_id "
        "WHERE i.purchase_id=? ORDER BY i.id", (purchase_id,)).fetchall()]
    return {**dict(row), "items": lines}


@router.post("/purchases/{purchase_id}/return")
def return_purchase(purchase_id: int, payload: dict = Body(...), user=Depends(_staff), conn=Depends(get_db),
                    idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    """Goods back to the supplier: stock goes down, what is owed goes down first, any rest comes back as money."""
    method = cash.method(conn, biz_id(user), payload.get("method"))
    wanted = payload.get("items") or []
    if not isinstance(wanted, list) or not wanted:
        raise HTTPException(400, "Choose what is going back.")

    def work():
        business = biz_id(user)
        conn.execute("UPDATE purchases SET total=total WHERE id=?", (purchase_id,))  # one return at a time
        bought = purchase(purchase_id, user, conn)
        lines = {line["id"]: line for line in bought["items"]}
        value = ZERO
        for item in wanted:
            line = lines.get(item.get("purchase_item_id")) if isinstance(item, dict) else None
            if not line:
                raise HTTPException(400, "That line does not belong to this purchase.")
            qty = number(item.get("qty"), "Return quantity", positive=True, default=0)
            left = Decimal(str(line["qty"])) - Decimal(str(line["returned"]))
            if qty > left:
                raise HTTPException(400, f"Only {db_number(left)} of '{line['product_name']}' can go back.")
            line["returned"] = db_number(Decimal(str(line["returned"])) + qty)
            done = conn.execute(
                "UPDATE products SET stock_qty=stock_qty-?, updated_at=? WHERE id=? AND business_id=? "
                "AND COALESCE(stock_qty,0)>=?",
                (db_number(qty), shop_now(), line["product_id"], business, db_number(qty)))
            if not done.rowcount:
                raise HTTPException(400, f"Not enough '{line['product_name']}' in stock to return.")
            total = money(qty * Decimal(str(line["cost_price"])))
            value += total
            conn.execute(
                "INSERT INTO purchase_returns(business_id, purchase_id, purchase_item_id, qty, total, user_id, created_at) "
                "VALUES(?,?,?,?,?,?,?)", (business, purchase_id, line["id"], db_number(qty), db_number(total),
                                          user["id"], shop_now()))
            conn.execute(
                "INSERT INTO stock_movements(product_id, qty, reason, ref_table, ref_id, user_id, created_at) "
                "VALUES(?,?,?,?,?,?,?)", (line["product_id"], db_number(-qty), "purchase return", "purchases",
                                          purchase_id, user["id"], shop_now()))
        credit = ZERO
        if bought["supplier_id"]:
            owed = money(Decimal(str(suppliers.find(conn, business, bought["supplier_id"], lock=True)["balance"] or 0)))
            credit = min(value, max(ZERO, owed))
            if credit > 0:
                suppliers.post(conn, business, bought["supplier_id"], purchase_id, "return", -credit, user["id"], "goods returned")
        back = money(value - credit)
        if back > 0:
            cash.record(conn, business, user["id"], "purchase refund", back, method, purchase_id)
        audit.log(conn, user["id"], "return", "purchase", purchase_id,
                  {"value": db_number(value), "credit": db_number(credit), "money_back": db_number(back)},
                  business_id=business)
        return {"ok": True, "value": db_number(value), "credit": db_number(credit), "money_back": db_number(back)}

    return _once(conn, user, f"purchase-return:{purchase_id}", payload, idempotency_key, work)


# ---------------------------------------------------------------- purchase orders
def _order(conn, business, order_id):
    row = conn.execute(
        "SELECT o.*, s.name AS supplier_name FROM purchase_orders o LEFT JOIN suppliers s ON s.id=o.supplier_id "
        "WHERE o.id=? AND o.business_id=?", (order_id, business)).fetchone()
    if not row:
        raise HTTPException(404, "Order not found.")
    lines = [dict(r) for r in conn.execute(
        "SELECT i.*, p.name AS product_name FROM purchase_order_items i LEFT JOIN products p ON p.id=i.product_id "
        "WHERE i.order_id=? ORDER BY i.id", (order_id,)).fetchall()]
    return {**dict(row), "items": lines,
            "total": db_number(sum((money(Decimal(str(i["qty"])) * Decimal(str(i["cost_price"]))) for i in lines), ZERO))}


def _order_fields(conn, business, payload):
    supplier_id = payload.get("supplier_id")
    suppliers.find(conn, business, supplier_id, active=True)
    lines = payload.get("items") or []
    if not isinstance(lines, list) or not lines:
        raise HTTPException(400, "Add at least one product to the order.")
    clean, seen = [], set()
    for line in lines:
        product = isinstance(line, dict) and conn.execute(
            "SELECT id FROM products WHERE id=? AND business_id=? AND is_archived=0",
            (line.get("product_id"), business)).fetchone()
        if not product or product["id"] in seen:
            raise HTTPException(400, "Choose each product once.")
        seen.add(product["id"])
        clean.append((product["id"], db_number(number(line.get("qty"), "Quantity", positive=True, default=0)),
                      db_number(number(line.get("cost_price"), "Unit cost", default=0))))
    return supplier_id, str(payload.get("note") or "")[:500], clean


def _write_lines(conn, order_id, lines):
    conn.execute("DELETE FROM purchase_order_items WHERE order_id=?", (order_id,))
    for product_id, qty, cost in lines:
        conn.execute("INSERT INTO purchase_order_items(order_id, product_id, qty, cost_price, received) "
                     "VALUES(?,?,?,?,0)", (order_id, product_id, qty, cost))


@router.get("/purchase-orders")
def orders(user=Depends(_staff), conn=Depends(get_db)):
    ids = conn.execute("SELECT id FROM purchase_orders WHERE business_id=? ORDER BY id DESC LIMIT 100",
                       (biz_id(user),)).fetchall()
    return {"items": [_order(conn, biz_id(user), r["id"]) for r in ids]}


@router.post("/purchase-orders")
def new_order(payload: dict = Body(...), user=Depends(_staff), conn=Depends(get_db),
              idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    def work():
        business = biz_id(user)
        supplier_id, note, lines = _order_fields(conn, business, payload)
        new = conn.execute(
            "INSERT INTO purchase_orders(business_id, supplier_id, status, note, user_id, created_at, updated_at) "
            "VALUES(?,?,'open',?,?,?,?)", (business, supplier_id, note, user["id"], shop_now(), shop_now())).lastrowid
        _write_lines(conn, new, lines)
        audit.log(conn, user["id"], "create", "purchase order", new, {"lines": len(lines)}, business_id=business)
        return _order(conn, business, new)

    return _once(conn, user, "purchase-order", payload, idempotency_key, work)


@router.put("/purchase-orders/{order_id}")
def edit_order(order_id: int, payload: dict = Body(...), user=Depends(_staff), conn=Depends(get_db)):
    business = biz_id(user)
    with savepoint(conn):
        conn.execute("UPDATE purchase_orders SET status=status WHERE id=?", (order_id,))
        if _order(conn, business, order_id)["status"] != "open":
            raise HTTPException(409, "Only an order with nothing received yet can be changed.")
        supplier_id, note, lines = _order_fields(conn, business, payload)
        conn.execute("UPDATE purchase_orders SET supplier_id=?, note=?, updated_at=? WHERE id=?",
                     (supplier_id, note, shop_now(), order_id))
        _write_lines(conn, order_id, lines)
        audit.log(conn, user["id"], "update", "purchase order", order_id, {"lines": len(lines)}, business_id=business)
    return _order(conn, business, order_id)


@router.post("/purchase-orders/{order_id}/cancel")
def cancel_order(order_id: int, user=Depends(_staff), conn=Depends(get_db)):
    business = biz_id(user)
    with savepoint(conn):
        done = conn.execute("UPDATE purchase_orders SET status='cancelled', updated_at=? WHERE id=? AND business_id=? "
                            "AND status IN ('open','partial')", (shop_now(), order_id, business))
        if not done.rowcount:
            raise HTTPException(409, "This order is already finished.")
        audit.log(conn, user["id"], "cancel", "purchase order", order_id, {}, business_id=business)
    return _order(conn, business, order_id)


@router.post("/purchase-orders/{order_id}/receive")
def receive_order(order_id: int, payload: dict = Body(...), user=Depends(_staff), conn=Depends(get_db),
                  idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    """Goods that actually arrived: only they enter stock, as one purchase carrying the invoice number."""
    def work():
        business = biz_id(user)
        conn.execute("UPDATE purchase_orders SET status=status WHERE id=?", (order_id,))
        order = _order(conn, business, order_id)
        if order["status"] not in ("open", "partial"):
            raise HTTPException(409, "This order has already been received or cancelled.")
        lines = {line["id"]: line for line in order["items"]}
        bought = []
        for item in payload.get("items") or []:
            line = lines.get(item.get("order_item_id")) if isinstance(item, dict) else None
            if not line:
                raise HTTPException(400, "That line does not belong to this order.")
            qty = number(item.get("qty"), "Received quantity", default=0)
            if qty == 0:
                continue
            left = Decimal(str(line["qty"])) - Decimal(str(line["received"]))
            if qty > left:
                raise HTTPException(400, f"Only {db_number(left)} of '{line['product_name']}' are still expected.")
            line["received"] = db_number(Decimal(str(line["received"])) + qty)
            conn.execute("UPDATE purchase_order_items SET received=? WHERE id=?", (line["received"], line["id"]))
            cost = item.get("cost_price") if item.get("cost_price") not in (None, "") else line["cost_price"]
            bought.append({"product_id": line["product_id"], "qty": db_number(qty), "cost_price": cost})
        if not bought:
            raise HTTPException(400, "Enter how many arrived.")
        recorded = create_purchase(
            payload={"supplier_id": order["supplier_id"], "ref": str(payload.get("ref") or f"PO-{order_id}")[:120],
                     "note": f"Order PO-{order_id}", "items": bought, "paid": payload.get("paid"),
                     "method": payload.get("method"), "order_id": order_id},
            user=user, conn=conn, idempotency_key="")
        complete = all(Decimal(str(line["received"])) >= Decimal(str(line["qty"])) for line in lines.values())
        conn.execute("UPDATE purchase_orders SET status=?, updated_at=? WHERE id=?",
                     ("received" if complete else "partial", shop_now(), order_id))
        return {"ok": True, "purchase_id": recorded["id"], "order": _order(conn, business, order_id)}

    return _once(conn, user, f"receive-order:{order_id}", payload, idempotency_key, work)


# ---------------------------------------------------------------- other income
@router.get("/income")
def income(from_d: str = "", to_d: str = "", source: str = "", page: int = 1, page_size: int = 25,
           user=Depends(_staff), conn=Depends(get_db)):
    page, page_size = max(page, 1), min(max(page_size, 1), 200)
    start, end = _dates(from_d, to_d)
    where = "i.business_id=? AND i.created_at BETWEEN ? AND ? AND i.source LIKE ?"
    params = (biz_id(user), start, end, f"%{source.strip()}%")
    total = conn.execute(f"SELECT COUNT(*) AS c, COALESCE(SUM(i.amount),0) AS s FROM other_income i WHERE {where}", params).fetchone()
    rows = conn.execute(
        "SELECT i.*, u.username AS user_name, EXISTS(SELECT 1 FROM other_income r WHERE r.reverses_id=i.id) AS reversed "
        f"FROM other_income i LEFT JOIN users u ON u.id=i.user_id WHERE {where} ORDER BY i.created_at DESC, i.id DESC "
        "LIMIT ? OFFSET ?", (*params, page_size, (page - 1) * page_size)).fetchall()
    return {"items": [dict(r) for r in rows], "total": total["c"], "sum": total["s"]}


@router.post("/income")
def add_income(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db),
               idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    amount = money(number(payload.get("amount"), "Amount", positive=True, default=0))
    method = cash.method(conn, biz_id(user), payload.get("method"))
    source = str(payload.get("source") or "Other").strip()[:80] or "Other"

    def work():
        new = conn.execute(
            "INSERT INTO other_income(business_id, source, amount, method, note, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
            (biz_id(user), source, db_number(amount), method, str(payload.get("note") or "")[:500], user["id"], shop_now())).lastrowid
        audit.log(conn, user["id"], "create", "income", new, {"amount": db_number(amount)}, business_id=biz_id(user))
        return {"ok": True, "id": new}

    return _once(conn, user, "income", payload, idempotency_key, work)


@router.post("/income/{income_id}/reverse")
def reverse_income(income_id: int, user=Depends(owner_only), conn=Depends(get_db)):
    business = biz_id(user)
    with savepoint(conn):
        conn.execute("UPDATE other_income SET amount=amount WHERE id=?", (income_id,))
        old = conn.execute("SELECT * FROM other_income WHERE id=? AND business_id=?", (income_id, business)).fetchone()
        if not old:
            raise HTTPException(404, "Entry not found.")
        if old["reverses_id"] or conn.execute("SELECT 1 FROM other_income WHERE reverses_id=?", (income_id,)).fetchone():
            raise HTTPException(409, "This entry has already been reversed.")
        # dated as the original, so that day's totals are right; the money moves today
        conn.execute(
            "INSERT INTO other_income(business_id, source, amount, method, note, user_id, created_at, reverses_id) "
            "VALUES(?,?,?,?,?,?,?,?)", (business, old["source"], -old["amount"], old["method"],
                                        f"Reversal of {old['source']} {old['amount']:g}", user["id"], old["created_at"], income_id))
        audit.log(conn, user["id"], "reverse", "income", income_id, {"amount": old["amount"]}, business_id=business)
    return {"ok": True}


# ---------------------------------------------------------------- cash drawer
def _shift(conn, row):
    shift = dict(row)
    if shift["status"] == "open":
        shift.update(cash.drawer(conn, row))
    else:
        shift.update(json.loads(shift.get("summary") or "{}"))
        shift["variance"] = db_number(money(Decimal(str(shift["closing_cash"])) - Decimal(str(shift["expected"]))))
    shift.pop("summary", None)
    return shift


@router.get("/shifts")
def shifts(user=Depends(current_user), conn=Depends(get_db)):
    """A cashier sees their own shifts; managers and the owner see everyone's."""
    mine_only = role_of(user) == "cashier"
    rows = conn.execute(
        "SELECT s.*, u.username FROM shifts s LEFT JOIN users u ON u.id=s.user_id WHERE s.business_id=? "
        + ("AND s.user_id=? " if mine_only else "") + "ORDER BY s.id DESC LIMIT 60",
        (biz_id(user), user["id"]) if mine_only else (biz_id(user),)).fetchall()
    items = [_shift(conn, r) for r in rows]
    return {"mine": next((s for s in items if s["status"] == "open" and s["user_id"] == user["id"]), None), "items": items}


@router.post("/shifts/open")
def open_shift(payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db)):
    opening = money(number(payload.get("opening_float"), "Starting cash", default=0))
    with savepoint(conn):
        conn.execute("UPDATE users SET id=id WHERE id=?", (user["id"],))  # one open shift per person
        if conn.execute("SELECT 1 FROM shifts WHERE user_id=? AND status='open'", (user["id"],)).fetchone():
            raise HTTPException(409, "Your shift is already open.")
        new = conn.execute(
            "INSERT INTO shifts(business_id, user_id, opened_at, opening_float, status) VALUES(?,?,?,?,'open')",
            (biz_id(user), user["id"], shop_now(), db_number(opening))).lastrowid
        audit.log(conn, user["id"], "open", "shift", new, {"opening": db_number(opening)}, business_id=biz_id(user))
    return shifts(user, conn)


def _own_open(conn, user, shift_id):
    row = conn.execute("SELECT * FROM shifts WHERE id=? AND business_id=? AND status='open'",
                       (shift_id, biz_id(user))).fetchone()
    if not row:
        raise HTTPException(404, "That shift is not open.")
    if row["user_id"] != user["id"] and role_of(user) == "cashier":
        raise HTTPException(403, "This is another person's shift.")
    return row


@router.post("/shifts/{shift_id}/cash")
def move_cash(shift_id: int, payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db),
              idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    amount = money(number(payload.get("amount"), "Amount", positive=True, default=0))
    reason = str(payload.get("reason") or "").strip()[:200]
    if not reason:
        raise HTTPException(400, "Say why the cash moved.")

    def work():
        row = _own_open(conn, user, shift_id)
        signed = amount if payload.get("direction") == "in" else -amount
        cash.record(conn, biz_id(user), row["user_id"], "drawer", signed, "cash", shift_id, reason)
        audit.log(conn, user["id"], "cash", "shift", shift_id, {"amount": db_number(signed), "reason": reason},
                  business_id=biz_id(user))
        return {"ok": True}

    return _once(conn, user, f"shift-cash:{shift_id}", payload, idempotency_key, work)


@router.post("/shifts/{shift_id}/close")
def close_shift(shift_id: int, payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db)):
    counted = money(number(payload.get("closing_cash"), "Counted cash", default=0))
    with savepoint(conn):
        conn.execute("UPDATE shifts SET status=status WHERE id=?", (shift_id,))
        row = _own_open(conn, user, shift_id)
        until = shop_now()
        figures = cash.drawer(conn, row, until)
        conn.execute("UPDATE shifts SET status='closed', closed_at=?, closing_cash=?, expected=?, summary=? WHERE id=?",
                     (until, db_number(counted), figures["expected"], json.dumps(figures), shift_id))
        audit.log(conn, user["id"], "close", "shift", shift_id,
                  {"expected": figures["expected"], "counted": db_number(counted)}, business_id=biz_id(user))
    return shifts(user, conn)


# ---------------------------------------------------------------- cash flow
@router.get("/reports/cashflow")
def cashflow(from_d: str = "", to_d: str = "", user=Depends(_staff), conn=Depends(get_db)):
    """Money that came in and went out in the period, by kind and by payment method."""
    start, end = _dates(from_d, to_d)
    moves = cash.movements(conn, biz_id(user), start, end)
    by_kind, by_method = {}, {}
    for move in moves:
        amount = Decimal(str(move["amount"]))
        by_kind[move["kind"]] = by_kind.get(move["kind"], ZERO) + amount
        line = by_method.setdefault(move["method"], {"method": move["method"], "in": ZERO, "out": ZERO})
        line["in" if amount >= 0 else "out"] += abs(amount)
    owed = conn.execute("SELECT COALESCE(SUM(balance),0) AS t FROM customers WHERE business_id=?", (biz_id(user),)).fetchone()["t"]
    owe = conn.execute("SELECT COALESCE(SUM(balance),0) AS t FROM suppliers WHERE business_id=?", (biz_id(user),)).fetchone()["t"]
    return {
        "kinds": [{"kind": k, "amount": db_number(money(v))} for k, v in sorted(by_kind.items())],
        "methods": [{"method": m["method"], "in": db_number(money(m["in"])), "out": db_number(money(m["out"])),
                     "net": db_number(money(m["in"] - m["out"]))} for m in by_method.values()],
        "net": db_number(money(sum(by_kind.values(), ZERO))), "receivables": owed, "payables": owe,
    }

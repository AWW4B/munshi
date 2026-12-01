"""Sales: checkout, receipts, history, voids. All money lives here only."""
from decimal import Decimal

from fastapi import APIRouter, Body, Depends, Header, HTTPException

from ..db import get_db, shop_now, next_counter
from ..services import cash
from .. import audit, cfields
from ..routers.deps import current_user, biz_id
from ..security import role_of
from ..services.money import allocate, db_number, money, number
from ..services.operations import (begin_idempotent, finish_idempotent,
                                   request_key, savepoint)
from ..services.returns import (record_return_item, returned_quantities)
from ..services import udhaar

router = APIRouter(prefix="/api/sales", tags=["sales"])
ZERO = Decimal("0")


def _manager(user):
    role = user.get("role") or role_of(user)
    if role not in ("owner", "manager", "superadmin"):
        raise HTTPException(403, "Manager or owner permission is required.")


def _standing_discount(conn, payload, biz):
    """What this customer's own discount comes to at list prices: anyone selling to them may give that much."""
    row = conn.execute("SELECT COALESCE(discount_percent,0) p FROM customers WHERE id=? AND business_id=? AND is_archived=0",
                       (payload.get("customer_id"), biz)).fetchone()
    if not row or not row["p"]:
        return ZERO
    total = ZERO
    for raw in payload.get("items") or []:
        if not isinstance(raw, dict):
            continue
        product = conn.execute("SELECT sale_price FROM products WHERE id=? AND business_id=?",
                               (raw.get("product_id"), biz)).fetchone()
        if product:
            total += number(raw.get("qty"), "Quantity", default=0) * number(product["sale_price"], "Sale price", default=0)
    return money(total * Decimal(str(row["p"])) / 100)


def _sale_permissions(conn, payload, user, biz):
    discount = number(payload.get("discount"), "Order discount", default=0)
    sensitive = discount > 0 and discount > _standing_discount(conn, payload, biz)
    for raw in payload.get("items") or []:
        if not isinstance(raw, dict):
            continue
        sensitive = sensitive or number(
            raw.get("discount"), "Line discount", default=0) > 0
        if raw.get("unit_price") is not None:
            prod = conn.execute(
                "SELECT sale_price FROM products WHERE id=? AND business_id=?",
                (raw.get("product_id"), biz)).fetchone()
            if prod and number(raw.get("unit_price"), "Unit price", default=0) != number(
                    prod["sale_price"], "Sale price", default=0):
                sensitive = True
    if sensitive:
        _manager(user)


def _sale_totals(conn, payload, biz):
    items_in = payload.get("items") or []
    if not isinstance(items_in, list) or not items_in:
        raise HTTPException(400, "Add at least one item to the sale.")
    # A product must consume stock once, against its aggregate quantity. Keep
    # one sale line per product and combine line discounts deterministically.
    merged = {}
    for raw in items_in:
        if not isinstance(raw, dict):
            raise HTTPException(400, "Each sale item must be an object.")
        pid = raw.get("product_id")
        prod = conn.execute(
            "SELECT * FROM products WHERE id=? AND is_archived=0 "
            "AND business_id=?", (pid, biz)).fetchone()
        if not prod:
            raise HTTPException(400, f"Product #{pid} not found.")
        qty = number(raw.get("qty"), "Quantity", positive=True, default=0)
        price = number(raw.get("unit_price") if raw.get("unit_price") is not None
                       else prod["sale_price"], "Unit price", default=0)
        disc = number(raw.get("discount"), "Line discount", default=0)
        taxp = number(prod["tax_percent"], "Tax percent", default=0)
        if pid in merged:
            item = merged[pid]
            if price != item["unit_price"]:
                raise HTTPException(400, f"Duplicate lines for '{prod['name']}' "
                                         "must use the same unit price.")
            item["qty"] += qty
            item["discount"] += disc
        else:
            merged[pid] = {"product": prod, "qty": qty, "unit_price": price,
                           "discount": disc, "tax_percent": taxp}

    items = list(merged.values())
    bases = []
    for item in items:
        gross = item["qty"] * item["unit_price"]
        if item["discount"] > gross:
            raise HTTPException(400, f"Discount exceeds the line total for "
                                     f"'{item['product']['name']}'.")
        bases.append(gross - item["discount"])
    subtotal = money(sum(bases, ZERO))
    order_disc = money(number(payload.get("discount"), "Order discount", default=0))
    if order_disc > subtotal:
        raise HTTPException(400, "Order discount must be between 0 and the "
                                 "subtotal.")

    order_shares = allocate(order_disc, bases)
    net_shares = allocate(subtotal - order_disc, bases)
    raw_taxes = [net * item["tax_percent"] / Decimal("100")
                 for net, item in zip(net_shares, items)]
    tax_total = money(sum(raw_taxes, ZERO))
    tax_shares = allocate(tax_total, raw_taxes)
    for item, order_share, net, tax in zip(items, order_shares, net_shares, tax_shares):
        item["order_discount"] = order_share
        item["tax"] = tax
        item["total"] = money(net + tax)
    total = money(subtotal - order_disc + tax_total)
    return items, subtotal, order_disc, tax_total, total


def _customer_for_business(conn, customer_id, biz):
    if customer_id in (None, ""):
        return None
    customer = conn.execute(
        "SELECT id FROM customers WHERE id=? AND business_id=? AND is_archived=0",
        (customer_id, biz)).fetchone()
    if not customer:
        raise HTTPException(400, "Customer not found for this business.")
    return customer["id"]


def _credit_limit(conn, user, biz, customer_id, more, override):
    """A customer with a limit cannot owe more than it, unless a manager or the owner allows it."""
    row = conn.execute("SELECT name, COALESCE(balance,0) AS balance, COALESCE(credit_limit,0) AS lim FROM customers "
                       "WHERE id=? AND business_id=?", (customer_id, biz)).fetchone()
    limit = money(Decimal(str(row["lim"])))
    after = money(Decimal(str(row["balance"])) + more)
    if limit > 0 and after > limit:
        if override:
            _manager(user)
            audit.log(conn, user["id"], "override", "credit limit", customer_id,
                      {"limit": db_number(limit), "owes_after": db_number(after)}, business_id=biz)
            return
        raise HTTPException(400, f"Over the credit limit: {row['name']} would owe {after}, the limit is {limit}. "
                                 "A manager or the owner can allow it.")


def _payment_inputs(payload):
    payments = payload.get("payments") or []
    if not isinstance(payments, list):
        raise HTTPException(400, "Payments must be a list.")
    result = []
    for payment in payments:
        if not isinstance(payment, dict):
            raise HTTPException(400, "Each payment must be an object.")
        amount = money(number(payment.get("amount"), "Payment amount",
                              positive=True, default=0))
        if payment.get("method") == "credit":
            continue  # udhaar is money not received: it is never a payment
        result.append({"method": payment.get("method") or "cash",
                       "amount": amount,
                       "reference": payment.get("reference") or ""})
    return result


@router.post("")
def create_sale(payload: dict = Body(...), user=Depends(current_user),
                conn=Depends(get_db), idempotency_key: str = Header(
                    default="", alias="Idempotency-Key")):
    biz = biz_id(user)
    key = request_key(payload, idempotency_key)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], "sale", key, payload)
        if replay is not None:
            return replay
        _sale_permissions(conn, payload, user, biz)
        items, subtotal, order_disc, tax_total, total = _sale_totals(
            conn, payload, biz)
        customer_id = _customer_for_business(conn, payload.get("customer_id"), biz)
        payments = _payment_inputs(payload)
        for payment in payments:
            cash.method(conn, biz, payment["method"])
        paid = money(sum((p["amount"] for p in payments), ZERO))
        # only cash can be handed back as change
        if sum((p["amount"] for p in payments if p["method"] != "cash"), ZERO) > total:
            raise HTTPException(400, "Only cash can be more than the total: change is given in cash.")
        if paid < total and not payload.get("allow_partial"):
            raise HTTPException(400, "Paid amount is less than the total. "
                                     "Enable partial payment to leave a balance.")
        if paid < total and not customer_id:
            raise HTTPException(400, "Choose the customer who owes the balance.")
        if paid < total:
            _credit_limit(conn, user, biz, customer_id, total - paid, payload.get("over_limit"))
        status = "completed" if paid >= total else "partial"
        change = money(paid - total) if paid >= total else money(0)
        n = next_counter(conn, "receipt")
        receipt_no = f"INV-{n:06d}"
        cur = conn.execute(
            "INSERT INTO sales(receipt_no, customer_id, user_id, business_id, "
            "subtotal, discount, tax, total, paid, change_due, status, note, "
            "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (receipt_no, customer_id, user["id"], biz, db_number(subtotal),
             db_number(order_disc), db_number(tax_total), db_number(total),
             db_number(paid), db_number(change), status,
             payload.get("note") or "", shop_now()))
        sale_id = cur.lastrowid
        for item in items:
            product = item["product"]
            qty = item["qty"]
            conn.execute(
                "INSERT INTO sale_items(sale_id, product_id, name_snapshot, qty, "
                "unit_price, discount, tax, total, unit_cost, order_discount) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (sale_id, product["id"], product["name"], db_number(qty),
                 db_number(item["unit_price"]), db_number(item["discount"]),
                 db_number(item["tax"]), db_number(item["total"]),
                 product["cost_price"], db_number(item["order_discount"])))
            # The conditional delta is the availability check: no stale stock
            # snapshot can make the quantity negative or oversell duplicates.
            updated = conn.execute(
                "UPDATE products SET stock_qty=stock_qty-?, updated_at=? "
                "WHERE id=? AND business_id=? AND COALESCE(stock_qty,0)>=?",
                (db_number(qty), shop_now(), product["id"], biz, db_number(qty)))
            if not updated.rowcount:
                current = conn.execute(
                    "SELECT stock_qty FROM products WHERE id=? AND business_id=?",
                    (product["id"], biz)).fetchone()
                available = current["stock_qty"] if current else 0
                raise HTTPException(400, f"Insufficient stock for "
                                         f"'{product['name']}' (available {available}).")
            conn.execute(
                "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
                "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (product["id"], db_number(-qty), "sale", "sales", sale_id,
                 user["id"], shop_now()))
        for payment in payments:
            conn.execute(
                "INSERT INTO payments(sale_id, method, amount, reference, "
                "created_at, user_id, business_id) VALUES(?,?,?,?,?,?,?)",
                (sale_id, payment["method"], db_number(payment["amount"]),
                 payment["reference"], shop_now(), user["id"], biz))
        if paid < total:
            udhaar.post(conn, biz, customer_id, sale_id, "sale", total - paid, user["id"], receipt_no)
        if payload.get("custom"):
            cfields.save_cfield_values(conn, "sales", sale_id,
                                       payload["custom"], user["id"])
        audit.log(conn, user["id"], "create", "sale", sale_id,
                  {"receipt_no": receipt_no, "total": db_number(total)})
        response = get_sale(sale_id, user, conn)
        finish_idempotent(conn, biz, user["id"], "sale", key, response)
        return response


@router.get("")
def list_sales(q: str = "", page: int = 1, page_size: int = 25,
               date_from: str = "", date_to: str = "",
               user=Depends(current_user), conn=Depends(get_db)):
    page_size = min(max(page_size, 1), 200)
    where, params = ["s.business_id=?"], [biz_id(user)]
    if q:
        where.append("(s.receipt_no LIKE ? OR c.name LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    if date_from:
        where.append("s.created_at >= ?")
        params.append(date_from)
    if date_to:
        where.append("s.created_at <= ?")
        params.append(date_to + " 23:59:59")
    wsql = " AND ".join(where)
    total = conn.execute(
        f"SELECT COUNT(*) c FROM sales s LEFT JOIN customers c "
        f"ON c.id=s.customer_id WHERE {wsql}", params).fetchone()["c"]
    rows = conn.execute(
        f"SELECT s.*, c.name AS customer_name, u.display_name AS cashier "
        f"FROM sales s LEFT JOIN customers c ON c.id=s.customer_id "
        f"LEFT JOIN users u ON u.id=s.user_id WHERE {wsql} "
        f"ORDER BY s.id DESC LIMIT ? OFFSET ?",
        (*params, page_size, (page - 1) * page_size)).fetchall()
    rows = [dict(r) for r in rows]
    for row in rows:  # what the "Still due" column shows; returns against udhaar are counted
        row["balance"] = (db_number(udhaar.sale_due(conn, row))
                          if row["status"] == "partial" and row["returned_for"] is None else 0)
    cfields.merge_cfields(conn, "sales", rows)
    # the whole filter, not just this page: cancelled bills are not sales
    due = ("CASE WHEN s.status<>'partial' OR s.returned_for IS NOT NULL THEN 0 "
           "WHEN s.customer_id IS NULL THEN s.total-s.paid ELSE "
           "COALESCE((SELECT SUM(l.amount) FROM customer_ledger l WHERE l.sale_id=s.id),0) END")
    sums = conn.execute(
        f"SELECT COALESCE(SUM(CASE WHEN s.status='voided' THEN 0 ELSE s.total END),0) sales, "
        f"COALESCE(SUM({due}),0) unpaid FROM sales s LEFT JOIN customers c ON c.id=s.customer_id WHERE {wsql}",
        params).fetchone()
    return {"items": rows, "total": total, "page": page, "page_size": page_size,
            "totals": {"sales": db_number(money(sums["sales"])), "unpaid": db_number(money(sums["unpaid"]))}}


@router.get("/cfields")
def sale_cfields(user=Depends(current_user), conn=Depends(get_db)):
    return {"fields": [cfields.cfield_dict(f)
                       for f in cfields.cfields_for(conn, "sales")]}


@router.get("/{sale_id}")
def get_sale(sale_id: int, user=Depends(current_user), conn=Depends(get_db)):
    s = conn.execute(
        "SELECT s.*, c.name AS customer_name, u.display_name AS cashier "
        "FROM sales s LEFT JOIN customers c ON c.id=s.customer_id "
        "LEFT JOIN users u ON u.id=s.user_id "
        "WHERE s.id=? AND s.business_id=?",
        (sale_id, biz_id(user))).fetchone()
    if not s:
        raise HTTPException(404, "Sale not found")
    sale = dict(s)
    sale["items"] = [dict(r) for r in conn.execute(
        "SELECT si.*, p.sku FROM sale_items si LEFT JOIN products p "
        "ON p.id=si.product_id WHERE si.sale_id=?", (sale_id,))]
    sale["payments"] = [dict(r) for r in conn.execute(
        "SELECT * FROM payments WHERE sale_id=?", (sale_id,))]
    sale["balance"] = (db_number(udhaar.sale_due(conn, sale))
                       if sale["status"] == "partial" and sale["returned_for"] is None else 0)
    cfields.merge_cfields(conn, "sales", [sale])
    return sale


@router.post("/{sale_id}/payments")
def add_payment(sale_id: int, payload: dict = Body(...),
                user=Depends(current_user), conn=Depends(get_db),
                idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    """Record a payment without allowing concurrent requests to overpay."""
    biz = biz_id(user)
    key = request_key(payload, idempotency_key)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], f"payment:{sale_id}", key, payload)
        if replay is not None:
            return replay
        s = conn.execute("SELECT * FROM sales WHERE id=? AND business_id=?",
                         (sale_id, biz)).fetchone()
        if not s:
            raise HTTPException(404, "Sale not found")
        if s["returned_for"] is not None or s["status"] not in ("partial", "completed"):
            raise HTTPException(400, f"A {s['status']} sale cannot take payments.")
        amount = money(number(payload.get("amount"), "Payment amount",
                              positive=True, default=0))
        method = payload.get("method") or "cash"
        if method == "credit":
            raise HTTPException(400, "Udhaar is not a payment.")
        method = cash.method(conn, biz, method)
        # Take the write lock, then read what is owed: two payments cannot both fit.
        conn.execute("UPDATE sales SET status=status WHERE id=? AND business_id=?", (sale_id, biz))
        s = conn.execute("SELECT * FROM sales WHERE id=? AND business_id=?", (sale_id, biz)).fetchone()
        udhaar.apply_to_sale(conn, biz, s, amount, method, payload.get("reference") or "", user["id"])
        current = conn.execute("SELECT * FROM sales WHERE id=?", (sale_id,)).fetchone()
        new_paid = money(number(current["paid"], "Paid amount", default=0))
        balance = udhaar.sale_due(conn, current)
        audit.log(conn, user["id"], "payment", "sale", sale_id,
                  {"amount": db_number(amount), "method": method,
                   "paid": db_number(new_paid), "status": current["status"]})
        response = {"ok": True, "paid": db_number(new_paid),
                    "status": current["status"], "balance": db_number(balance)}
        finish_idempotent(conn, biz, user["id"], f"payment:{sale_id}", key, response)
        return response


@router.post("/{sale_id}/void")
def void_sale(sale_id: int, user=Depends(current_user), conn=Depends(get_db)):
    _manager(user)
    biz = biz_id(user)
    with savepoint(conn):
        # Acquire SQLite's write lock before reading returned quantities.
        conn.execute("UPDATE sales SET status=status WHERE id=? AND business_id=?",
                     (sale_id, biz))
        s = conn.execute("SELECT * FROM sales WHERE id=? AND business_id=?",
                         (sale_id, biz)).fetchone()
        if not s:
            raise HTTPException(404, "Sale not found")
        if s["returned_for"] is not None or s["status"] not in ("completed", "partial"):
            raise HTTPException(400, f"A {s['status']} sale cannot be voided.")
        original_items = conn.execute(
            "SELECT * FROM sale_items WHERE sale_id=? ORDER BY id", (sale_id,)).fetchall()
        returned = returned_quantities(conn, sale_id, original_items)
        for item in original_items:
            if not item["product_id"]:
                continue
            original = number(item["qty"], "Sale quantity", default=0)
            remaining = max(ZERO, original - returned.get(item["id"], ZERO))
            if remaining <= 0:
                continue
            conn.execute(
                "UPDATE products SET stock_qty=stock_qty+?,updated_at=? "
                "WHERE id=? AND business_id=?",
                (db_number(remaining), shop_now(), item["product_id"], biz))
            conn.execute(
                "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
                "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                (item["product_id"], db_number(remaining), "void", "sales", sale_id,
                 user["id"], shop_now()))
        # Money collected for this sale and not yet refunded is handed back, so the drawer expects it gone.
        back = conn.execute(
            "SELECT method, SUM(amount) amount FROM payments WHERE sale_id=? OR sale_id IN "
            "(SELECT id FROM sales WHERE returned_for=?) GROUP BY method", (sale_id, sale_id)).fetchall()
        change = money(Decimal(str(s["change_due"] or 0)))
        refunded = ZERO
        for row in back:
            amount = money(Decimal(str(row["amount"] or 0)) - (change if row["method"] == "cash" else ZERO))
            if amount <= 0:
                continue
            refunded += amount
            conn.execute(
                "INSERT INTO payments(sale_id, method, amount, reference, created_at, user_id, business_id) "
                "VALUES(?,?,?,?,?,?,?)",
                (sale_id, row["method"], db_number(-amount), "void", shop_now(), user["id"], biz))
        due = udhaar.sale_due(conn, s)
        if s["customer_id"] and due > 0:
            udhaar.post(conn, biz, s["customer_id"], sale_id, "void", -due, user["id"], s["receipt_no"])
        conn.execute("UPDATE sales SET status='voided' WHERE id=? AND business_id=? "
                     "AND returned_for IS NULL AND status IN ('completed','partial')",
                     (sale_id, biz))
        # Its returns go with it: left counting, they would show as negative sales with nothing to set against.
        conn.execute("UPDATE sales SET status='voided' WHERE returned_for=? AND business_id=?", (sale_id, biz))
        audit.log(conn, user["id"], "void", "sale", sale_id,
                  {"receipt_no": s["receipt_no"], "total": s["total"], "refunded": db_number(refunded)})
    return {"ok": True, "refunded": db_number(refunded)}


@router.post("/{sale_id}/return")
def return_sale(sale_id: int, payload: dict = Body(...),
                user=Depends(current_user), conn=Depends(get_db),
                idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    """Return selected original lines with exact cumulative value allocation."""
    _manager(user)
    biz = biz_id(user)
    key = request_key(payload, idempotency_key)
    with savepoint(conn):
        replay = begin_idempotent(conn, biz, user["id"], f"return:{sale_id}", key, payload)
        if replay is not None:
            return replay
        # Serialize concurrent returns before reading cumulative quantities.
        conn.execute("UPDATE sales SET status=status WHERE id=? AND business_id=?",
                     (sale_id, biz))
        s = conn.execute("SELECT * FROM sales WHERE id=? AND business_id=?",
                         (sale_id, biz)).fetchone()
        if not s:
            raise HTTPException(404, "Sale not found")
        if s["returned_for"] is not None or s["status"] not in ("completed", "partial"):
            raise HTTPException(400, "Only active completed or partial sales can be returned.")
        req_items = payload.get("items") or []
        if not isinstance(req_items, list) or not req_items:
            raise HTTPException(400, "Select at least one line to return.")
        original_items = conn.execute("SELECT * FROM sale_items WHERE sale_id=? ORDER BY id",
                                      (sale_id,)).fetchall()
        sale_items = {row["id"]: row for row in original_items}
        requested = {}
        for raw in req_items:
            if not isinstance(raw, dict) or raw.get("sale_item_id") not in sale_items:
                raise HTTPException(400, "That line does not belong to this sale.")
            item_id = raw["sale_item_id"]
            qty = number(raw.get("qty"), "Return quantity", positive=True, default=0)
            requested[item_id] = requested.get(item_id, ZERO) + qty

        returned_by_item = returned_quantities(conn, sale_id, original_items)

        bases = [number(si["qty"], "Sale quantity", default=0)
                 * number(si["unit_price"], "Unit price", default=0)
                 - number(si["discount"], "Line discount", default=0)
                 for si in original_items]
        order_discount = money(number(s["discount"], "Order discount", default=0))
        if order_discount > money(sum(bases, ZERO)):
            raise HTTPException(400, "The original sale has invalid discount totals.")
        original_subtotal = money(number(s["subtotal"], "Sale subtotal", default=0))
        net_shares = allocate(original_subtotal - order_discount, bases)
        net_by_item = {si["id"]: net for si, net in zip(original_items, net_shares)}

        lines, refund_net, refund_tax = [], ZERO, ZERO
        for item_id, qty in requested.items():
            si = sale_items[item_id]
            original_qty = number(si["qty"], "Sale quantity", positive=True)
            before = returned_by_item.get(si["id"], ZERO)
            if before + qty > original_qty:
                remaining = max(ZERO, original_qty - before)
                raise HTTPException(
                    400, f"Cannot return {qty} of '{si['name_snapshot']}': only "
                         f"{remaining} remain un-returned.")
            line_net = net_by_item[item_id]
            line_tax = money(number(si["tax"], "Line tax", default=0))

            def allocated(amount, cumulative_qty):
                return money(amount * cumulative_qty / original_qty)

            net = allocated(line_net, before + qty) - allocated(line_net, before)
            tax = allocated(line_tax, before + qty) - allocated(line_tax, before)
            refund_net += net
            refund_tax += tax
            lines.append({"si": si, "qty": qty, "refund": money(net),
                          "tax": money(tax)})
        refund_net, refund_tax = money(refund_net), money(refund_tax)
        refund = money(refund_net + refund_tax)
        if refund <= 0:
            raise HTTPException(400, "Refund amount must be positive.")

        # What the customer still owes on this sale is reduced first; only the rest
        # goes back as money, and never more than was actually collected.
        previous = conn.execute(
            "SELECT COALESCE(SUM(total),0) refunded, COALESCE(SUM(paid),0) cash FROM sales "
            "WHERE returned_for=? AND status='returned'", (sale_id,)).fetchone()
        refunded_before = money(-Decimal(str(previous["refunded"] or 0)))
        cash_before = money(-Decimal(str(previous["cash"] or 0)))
        original_total = money(number(s["total"], "Sale total", default=0))
        paid = money(number(s["paid"], "Paid amount", default=0))
        if refund > money(original_total - refunded_before):
            raise HTTPException(400, "Refund exceeds the value of the sale.")
        credit_part = min(refund, udhaar.sale_due(conn, s)) if s["customer_id"] else ZERO
        cash_part = money(refund - credit_part)
        refundable = money(max(ZERO, min(original_total, max(ZERO, paid)) - cash_before))
        if cash_part > refundable:
            raise HTTPException(400, f"Refund exceeds the remaining paid amount "
                                     f"({refundable}).")

        n = next_counter(conn, "receipt")
        receipt_no = f"RET-{n:06d}"
        restock = payload.get("restock", True)
        cur = conn.execute(
            "INSERT INTO sales(receipt_no, customer_id, user_id, business_id, "
            "subtotal, discount, tax, total, paid, change_due, status, note, "
            "returned_for, created_at) VALUES(?,?,?,?,?,?,?,?,?,0,'returned',?,?,?)",
            (receipt_no, s["customer_id"], user["id"], biz,
             db_number(-refund_net), 0, db_number(-refund_tax), db_number(-refund),
             db_number(-cash_part), payload.get("note") or "", sale_id, shop_now()))
        ret_id = cur.lastrowid
        for line in lines:
            si = line["si"]
            return_item = conn.execute(
                "INSERT INTO sale_items(sale_id, product_id, name_snapshot, "
                "qty, unit_price, discount, tax, total, unit_cost, order_discount) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ret_id, si["product_id"], si["name_snapshot"], db_number(-line["qty"]),
                 si["unit_price"], 0, db_number(-line["tax"]),
                 db_number(-(line["refund"] + line["tax"])), si["unit_cost"], 0))
            record_return_item(conn, return_item.lastrowid, si["id"], line["qty"])
            if restock and si["product_id"]:
                conn.execute(
                    "UPDATE products SET stock_qty=stock_qty+?,updated_at=? "
                    "WHERE id=? AND business_id=?",
                    (db_number(line["qty"]), shop_now(), si["product_id"], biz))
                conn.execute(
                    "INSERT INTO stock_movements(product_id, qty, reason, ref_table, "
                    "ref_id, user_id, created_at) VALUES(?,?,?,?,?,?,?)",
                    (si["product_id"], db_number(line["qty"]), "return", "sales", ret_id,
                     user["id"], shop_now()))
        if cash_part > 0:
            conn.execute(
                "INSERT INTO payments(sale_id, method, amount, reference, "
                "created_at, user_id, business_id) VALUES(?,?,?,?,?,?,?)",
                (ret_id, cash.method(conn, biz, payload.get("method")), db_number(-cash_part),
                 payload.get("reference") or "", shop_now(), user["id"], biz))
        if credit_part > 0:
            udhaar.post(conn, biz, s["customer_id"], sale_id, "return", -credit_part,
                        user["id"], receipt_no)
            if udhaar.sale_due(conn, s) <= 0:
                conn.execute("UPDATE sales SET status='completed' WHERE id=?", (sale_id,))
        audit.log(conn, user["id"], "return", "sale", sale_id,
                  {"return_sale": ret_id, "receipt_no": receipt_no,
                   "refund": db_number(refund)})
        response = get_sale(ret_id, user, conn)
        finish_idempotent(conn, biz, user["id"], f"return:{sale_id}", key, response)
        return response

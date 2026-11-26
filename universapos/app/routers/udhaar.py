"""A customer's udhaar: the ledger, and receiving a payment."""
from fastapi import APIRouter, Body, Depends, Header, HTTPException

from .. import audit
from ..db import get_db
from ..services import udhaar
from ..services.money import money, number
from ..services.operations import begin_idempotent, finish_idempotent, request_key, savepoint
from .deps import biz_id, current_user

router = APIRouter(prefix="/api/customers", tags=["udhaar"])
METHODS = ("cash", "card", "wallet", "bank")


@router.get("/{customer_id}/ledger")
def ledger(customer_id: int, user=Depends(current_user), conn=Depends(get_db)):
    business = biz_id(user)
    customer = conn.execute("SELECT id, name, phone, COALESCE(balance,0) AS balance FROM customers "
                            "WHERE id=? AND business_id=?", (customer_id, business)).fetchone()
    if not customer:
        raise HTTPException(404, "Customer not found.")
    rows = conn.execute(
        "SELECT l.id, l.entry_type, l.amount, l.note, l.created_at, s.receipt_no "
        "FROM customer_ledger l LEFT JOIN sales s ON s.id=l.sale_id "
        "WHERE l.business_id=? AND l.customer_id=? ORDER BY l.id", (business, customer_id)).fetchall()
    # Walk backwards from today's balance, so each line shows the balance after it.
    running, entries = float(customer["balance"]), []
    for row in reversed(rows):
        entries.append({**dict(row), "balance_after": round(running, 2)})
        running -= row["amount"]
    purchases = conn.execute(
        "SELECT receipt_no, total, paid, status, created_at FROM sales "
        "WHERE business_id=? AND customer_id=? ORDER BY id DESC LIMIT 100", (business, customer_id)).fetchall()
    return {"customer": dict(customer), "entries": entries[::-1], "purchases": [dict(p) for p in purchases]}


@router.post("/{customer_id}/payments")
def receive_payment(customer_id: int, payload: dict = Body(...), user=Depends(current_user),
                    conn=Depends(get_db), idempotency_key: str = Header(default="", alias="Idempotency-Key")):
    business = biz_id(user)
    amount = money(number(payload.get("amount"), "Payment amount", positive=True, default=0))
    method = payload.get("method") or "cash"
    if method not in METHODS:
        raise HTTPException(400, "Choose cash, card, wallet or bank.")
    key = request_key(payload, idempotency_key)
    with savepoint(conn):
        replay = begin_idempotent(conn, business, user["id"], f"udhaar:{customer_id}", key, payload)
        if replay is not None:
            return replay
        response = udhaar.receive(conn, business, customer_id, amount, method, user["id"],
                                  str(payload.get("note") or "")[:200])
        audit.log(conn, user["id"], "payment", "customer", customer_id,
                  {"amount": response["paid"], "method": method, "balance": response["balance"]})
        finish_idempotent(conn, business, user["id"], f"udhaar:{customer_id}", key, response)
        return response

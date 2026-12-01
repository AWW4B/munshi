"""WhatsApp: setup by the Owner, sending receipts, reminders, statements and supplier orders, and retrying."""
import json

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import audit
from ..db import get_db, get_setting, shop_now
from ..security import role_of
from ..services import whatsapp
from ..services.operations import savepoint
from .deps import biz_id, current_user, owner_only

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


def _staff(user):
    return role_of(user) in ("owner", "manager")


@router.get("/status")
def status(user=Depends(current_user), conn=Depends(get_db)):
    return {"ready": whatsapp.ready(conn, biz_id(user))}


@router.get("/setup")
def setup(user=Depends(owner_only), conn=Depends(get_db)):
    business = biz_id(user)
    return {**whatsapp.config(conn, business), "ready": whatsapp.ready(conn, business),
            "kinds": [{"kind": k, "title": v[0], "text": v[2]} for k, v in whatsapp.KINDS.items()]}


@router.post("/setup")
def save_setup(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    business = biz_id(user)
    with savepoint(conn):
        whatsapp.save_config(conn, business, payload)
        audit.log(conn, user["id"], "update", "whatsapp setup", None,
                  {"changed": sorted(k for k in payload if k != "token"), "token_changed": bool(payload.get("token"))},
                  business_id=business)
    return setup(user, conn)


def _money(conn, business, value) -> str:
    currency = (get_setting(conn, f"tenant:{business}:currency", "") or "Rs.").strip()
    return f"{currency} {float(value or 0):,.2f}".replace(".00", "")


def _compose(conn, user, kind: str, ref: int):
    """(recipient name, phone, template values, the record's key) read from the shop's records now."""
    business = biz_id(user)
    shop = get_setting(conn, f"tenant:{business}:shop_name", "") or "our shop"
    cash = lambda v: _money(conn, business, v)  # noqa: E731
    if kind == "receipt":
        sale = conn.execute("SELECT s.*, c.name AS cname, c.phone AS cphone FROM sales s LEFT JOIN customers c ON c.id=s.customer_id "
                            "WHERE s.id=? AND s.business_id=?", (ref, business)).fetchone()
        if not sale or sale["status"] == "voided":
            raise HTTPException(404, "Sale not found.")
        name = sale["cname"] or "Customer"
        return name, sale["cphone"], [name, shop, sale["receipt_no"], cash(sale["total"]), cash(sale["paid"])], sale["customer_id"]
    if kind in ("reminder", "statement"):
        c = conn.execute("SELECT * FROM customers WHERE id=? AND business_id=?", (ref, business)).fetchone()
        if not c:
            raise HTTPException(404, "Customer not found.")
        if kind == "reminder":
            if (c["balance"] or 0) <= 0:
                raise HTTPException(400, f"{c['name']} owes nothing.")
            return c["name"], c["phone"], [c["name"], shop, cash(c["balance"])], c["id"]
        rows = conn.execute("SELECT created_at, amount FROM customer_ledger WHERE customer_id=? AND business_id=? "
                            "ORDER BY created_at DESC, id DESC LIMIT 5", (ref, business)).fetchall()
        latest = "; ".join(f"{r['created_at'][:10]} {'+' if r['amount'] > 0 else '-'}{cash(abs(r['amount']))}" for r in rows) or "none"
        return c["name"], c["phone"], [c["name"], shop, cash(c["balance"]), latest], c["id"]
    order = conn.execute("SELECT o.*, s.name AS sname, s.phone AS sphone FROM purchase_orders o JOIN suppliers s ON s.id=o.supplier_id "
                         "WHERE o.id=? AND o.business_id=?", (ref, business)).fetchone()
    if not order or order["status"] == "cancelled":
        raise HTTPException(404, "Order not found.")
    lines = conn.execute("SELECT p.name, i.qty FROM purchase_order_items i JOIN products p ON p.id=i.product_id WHERE i.order_id=?",
                         (ref,)).fetchall()
    wanted = ", ".join(f"{r['qty']:g} x {r['name']}" for r in lines)[:900]
    return order["sname"], order["sphone"], [order["sname"], shop, f"PO-{ref}", wanted], f"s{order['supplier_id']}"


def _allowed(user, kind):
    if kind not in whatsapp.KINDS:
        raise HTTPException(400, "Unknown kind of message.")
    if whatsapp.KINDS[kind][3] == "staff" and not _staff(user):
        raise HTTPException(403, "A manager or the owner sends this.")


@router.get("/preview")
def preview(kind: str, ref: int, user=Depends(current_user), conn=Depends(get_db)):
    _allowed(user, kind)
    name, phone, values, who = _compose(conn, user, kind, ref)
    text = whatsapp.KINDS[kind][2]
    for i, value in enumerate(values, 1):
        text = text.replace("{{%d}}" % i, value)
    confirmed = get_setting(conn, f"tenant:{biz_id(user)}:wa_number:{who}", "") if who else ""
    return {"name": name, "phone": confirmed or phone or "", "confirmed": bool(confirmed), "text": text}


@router.post("/send")
def send(payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db)):
    kind, ref = str(payload.get("kind")), payload.get("ref")
    _allowed(user, kind)
    if not isinstance(ref, int):
        raise HTTPException(400, "Choose what to send.")
    business = biz_id(user)
    if not whatsapp.ready(conn, business):
        raise HTTPException(400, "WhatsApp is not set up. The Owner does that under Manage, WhatsApp.")
    name, phone, values, who = _compose(conn, user, kind, ref)
    to = whatsapp.number(payload.get("phone") or phone, whatsapp.config(conn, business)["country_code"])
    saved = get_setting(conn, f"tenant:{business}:wa_number:{who}", "") if who else ""
    if saved != to and payload.get("confirmed") is not True:
        raise HTTPException(400, "Confirm that this is their WhatsApp number.")
    key = str(payload.get("idempotency_key") or "")[:100]
    if not key:
        raise HTTPException(400, "The request is incomplete. Try again.")
    from ..db import set_setting
    with savepoint(conn):
        known = conn.execute("SELECT id FROM wa_messages WHERE business_id=? AND dedupe=?", (business, key)).fetchone()
        if known:
            message_id = None
        else:
            message_id = conn.execute(
                "INSERT INTO wa_messages(business_id, dedupe, kind, ref_id, recipient, to_number, template, params, status, "
                "error, attempts, user_id, created_at) VALUES(?,?,?,?,?,?,?,?,'pending','',0,?,?)",
                (business, key, kind, ref, name, to, whatsapp.config(conn, business)["templates"][kind],
                 json.dumps(values, ensure_ascii=False), user["id"], shop_now())).lastrowid
            if who:
                set_setting(conn, f"tenant:{business}:wa_number:{who}", to)
            audit.log(conn, user["id"], "send", "whatsapp", message_id, {"kind": kind, "ref": ref}, business_id=business)
    if message_id is None:  # the same press arriving twice
        row = conn.execute("SELECT id, status, error FROM wa_messages WHERE id=?", (known["id"],)).fetchone()
        return dict(row)
    return whatsapp.deliver(conn, business, message_id)


@router.get("/messages")
def messages(user=Depends(current_user), conn=Depends(get_db)):
    if not _staff(user):
        raise HTTPException(403, "A manager or the owner sees sent messages.")
    rows = conn.execute("SELECT id, kind, recipient, to_number, status, error, attempts, created_at, sent_at FROM wa_messages "
                        "WHERE business_id=? ORDER BY id DESC LIMIT 100", (biz_id(user),)).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/messages/{message_id}/retry")
def retry(message_id: int, payload: dict = Body(default={}), user=Depends(current_user), conn=Depends(get_db)):
    if not _staff(user):
        raise HTTPException(403, "A manager or the owner retries messages.")
    business = biz_id(user)
    with savepoint(conn):
        # claim it first, so two presses cannot send it twice
        row = conn.execute("SELECT status FROM wa_messages WHERE id=? AND business_id=?", (message_id, business)).fetchone()
        if not row:
            raise HTTPException(404, "Message not found.")
        if row["status"] == "sent":
            raise HTTPException(409, "This message was already sent.")
        if row["status"] == "sending":
            raise HTTPException(409, "This message is being sent now.")
        if row["status"] == "unsure" and payload.get("anyway") is not True:
            raise HTTPException(409, "It may already have arrived. Check with them, then choose send anyway.")
        conn.execute("UPDATE wa_messages SET status='sending' WHERE id=?", (message_id,))
    return whatsapp.deliver(conn, business, message_id)

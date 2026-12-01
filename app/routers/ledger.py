"""Old paper ledgers (A18): keep the picture, draft the entries, let the Owner correct them, import what is approved.

Imported entries change only what the customer owes. They are history, so no money is added to today's drawer.
"""
import datetime as dt
import hashlib
import json

from fastapi import APIRouter, Body, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .. import audit
from ..db import DATA_DIR, get_db, shop_now
from ..services import ledger_read, udhaar
from ..services.money import db_number, money, number
from ..services.operations import savepoint
from .deps import biz_id, owner_only

router = APIRouter(prefix="/api/ledger", tags=["ledger"])
FOLDER = DATA_DIR / "ledger"
MAX_IMAGE = 10 * 1024 * 1024
KINDS = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"))
MAX_ROWS = 300


def _computer_only(request: Request):
    """A phone may photograph a page; checking and importing money records happens on the computer."""
    if "pos_phone" in request.scope:
        raise HTTPException(403, "Check and import this page on the shop computer.")


def _page(conn, user, page_id: int):
    row = conn.execute("SELECT * FROM ledger_pages WHERE id=? AND business_id=?", (page_id, biz_id(user))).fetchone()
    if not row:
        raise HTTPException(404, "Page not found.")
    return row


def _flags(rows: list, names: dict) -> list:
    """What a person still has to look at, worked out again every time."""
    out = []
    for row in rows:
        flags = []
        if row.get("imported"):
            out.append({**row, "flags": []})
            continue
        confidence = row.get("confidence")
        if confidence is not None and confidence < ledger_read.SURE and not row.get("checked"):
            flags.append("read with low confidence")
        if row.get("several_numbers") and not row.get("checked"):
            flags.append("several numbers on the line")
        if not row.get("date"):
            flags.append("no date")
        if row.get("amount") in ("", None):
            flags.append("no amount")
        if not row.get("customer_id"):
            matches = names.get(str(row.get("name") or "").strip().lower(), [])
            if len(matches) == 1:
                row = {**row, "customer_id": matches[0]}
            else:
                flags.append("several customers have this name" if matches else "choose or create the customer")
        out.append({**row, "flags": flags})
    return out


def _view(conn, user, page) -> dict:
    names: dict = {}
    for c in conn.execute("SELECT id, name FROM customers WHERE business_id=? AND is_archived=0", (biz_id(user),)):
        names.setdefault(c["name"].strip().lower(), []).append(c["id"])
    return {"id": page["id"], "filename": page["filename"], "engine": page["engine"], "message": page["message"],
            "created_at": page["created_at"], "rows": _flags(json.loads(page["rows"]), names)}


@router.get("/pages")
def pages(user=Depends(owner_only), conn=Depends(get_db)):
    found = conn.execute("SELECT * FROM ledger_pages WHERE business_id=? ORDER BY id DESC LIMIT 200", (biz_id(user),)).fetchall()
    items = []
    for page in found:
        rows = json.loads(page["rows"])
        items.append({"id": page["id"], "filename": page["filename"], "created_at": page["created_at"], "entries": len(rows),
                      "imported": sum(bool(r.get("imported")) for r in rows)})
    reader = ledger_read.engine()
    return {"items": items, "reader": reader["languages"] if reader else None}


@router.post("/pages")
async def add_page(file: UploadFile = File(...), user=Depends(owner_only), conn=Depends(get_db)):
    data = await file.read(MAX_IMAGE + 1)
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "The picture is over 10 MB.")
    suffix = next((s for magic, s in KINDS if data.startswith(magic)), None)
    if not suffix:
        raise HTTPException(400, "Use a JPG or PNG picture.")
    business, mark = biz_id(user), hashlib.sha256(data).hexdigest()
    if conn.execute("SELECT 1 FROM ledger_pages WHERE business_id=? AND sha256=?", (business, mark)).fetchone():
        raise HTTPException(409, "This picture was already added.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / f"{business}-{mark}{suffix}"
    path.write_bytes(data)
    try:
        engine, rows = ledger_read.read(path)
        message = "" if engine != "none" else "No reader is installed. Type the entries while looking at the picture."
        if engine != "none" and not rows:
            message = "Nothing could be read. Type the entries while looking at the picture."
    except RuntimeError as exc:
        engine, rows, message = "failed", [], str(exc)
    name = (file.filename or "page")[-120:]
    page_id = conn.execute(
        "INSERT INTO ledger_pages(business_id, sha256, filename, path, engine, message, rows, user_id, created_at) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (business, mark, name, path.name, engine, message, json.dumps(rows, ensure_ascii=False), user["id"], shop_now())).lastrowid
    audit.log(conn, user["id"], "create", "ledger page", page_id, {"file": name}, business_id=business)
    return {"id": page_id, "entries": len(rows), "message": message}


@router.get("/pages/{page_id}", dependencies=[Depends(_computer_only)])
def page(page_id: int, user=Depends(owner_only), conn=Depends(get_db)):
    return _view(conn, user, _page(conn, user, page_id))


@router.get("/pages/{page_id}/image", dependencies=[Depends(_computer_only)])
def image(page_id: int, user=Depends(owner_only), conn=Depends(get_db)):
    path = FOLDER / _page(conn, user, page_id)["path"]
    if not path.is_file():
        raise HTTPException(404, "The picture is missing from this computer.")
    return FileResponse(path)


def _clean(row: dict) -> dict:
    kept = {key: row.get(key) for key in ("raw", "confidence", "several_numbers", "checked")}
    amount = row.get("amount")
    if amount not in ("", None):
        amount = db_number(money(number(amount, "Amount", positive=True)))
    date = str(row.get("date") or "")
    if date:
        try:
            if dt.date.fromisoformat(date) > dt.date.fromisoformat(shop_now()[:10]):
                raise HTTPException(400, f"{date} is in the future.")
        except ValueError:
            raise HTTPException(400, "Dates must look like YYYY-MM-DD.")
    customer = row.get("customer_id")
    return {**kept, "name": str(row.get("name") or "")[:80], "note": str(row.get("note") or "")[:200], "date": date,
            "amount": "" if amount in ("", None) else amount, "type": "payment" if row.get("type") == "payment" else "credit",
            "customer_id": int(customer) if str(customer or "").isdigit() else None}


@router.put("/pages/{page_id}", dependencies=[Depends(_computer_only)])
def save(page_id: int, payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    """Keep the corrections. Rows already imported cannot be changed here."""
    with savepoint(conn):
        stored = json.loads(_page(conn, user, page_id)["rows"])
        sent = payload.get("rows")
        if not isinstance(sent, list) or len(sent) > MAX_ROWS or not all(isinstance(r, dict) for r in sent):
            raise HTTPException(400, f"Send up to {MAX_ROWS} entries.")
        done = [r for r in stored if r.get("imported")]
        fresh = [{**_clean(r), "checked": True} for r in sent if not r.get("imported")]
        conn.execute("UPDATE ledger_pages SET rows=? WHERE id=?", (json.dumps(done + fresh, ensure_ascii=False), page_id))
    return _view(conn, user, _page(conn, user, page_id))


@router.post("/pages/{page_id}/import", dependencies=[Depends(_computer_only)])
def import_rows(page_id: int, payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    """Write the approved rows to the customers' udhaar, all or none. An entry already imported is refused
    unless the Owner says it really happened twice."""
    business = biz_id(user)
    chosen = payload.get("rows")
    if not isinstance(chosen, list) or not chosen or not all(isinstance(i, int) for i in chosen):
        raise HTTPException(400, "Choose the entries to import.")
    allowed_twice = set(payload.get("twice") or [])
    with savepoint(conn):
        conn.execute("UPDATE ledger_pages SET rows=rows WHERE id=?", (page_id,))  # one import at a time
        rows = json.loads(_page(conn, user, page_id)["rows"])
        if any(not 0 <= i < len(rows) for i in chosen) or len(set(chosen)) != len(chosen):
            raise HTTPException(400, "Save the page and choose the entries again.")
        # udhaar given before money received, oldest first, so a payment never finds nothing owed
        for i in sorted(chosen, key=lambda i: (rows[i].get("date") or "", rows[i].get("type") == "payment")):
            row, label = rows[i], f"Entry {i + 1}"
            if row.get("imported"):
                raise HTTPException(409, f"{label} was already imported.")
            if not row.get("date") or row.get("amount") in ("", None):
                raise HTTPException(400, f"{label} needs a date and an amount.")
            customer = row.get("customer_id")
            if not customer:
                name = row.get("name", "").strip()
                same = conn.execute("SELECT id FROM customers WHERE business_id=? AND is_archived=0 AND LOWER(name)=LOWER(?)",
                                    (business, name)).fetchall()
                if len(same) == 1:
                    customer = same[0]["id"]
                elif not name or same or i not in set(payload.get("create") or []):
                    raise HTTPException(400, f"{label}: choose the customer, or tick New customer.")
                else:
                    customer = conn.execute("INSERT INTO customers(name, business_id, balance, created_at, updated_at) "
                                            "VALUES(?,?,0,?,?)", (name, business, shop_now(), shop_now())).lastrowid
            found = conn.execute("SELECT balance, name FROM customers WHERE id=? AND business_id=?", (customer, business)).fetchone()
            if not found:
                raise HTTPException(400, f"{label}: that customer does not exist.")
            amount = money(row["amount"])
            signed = amount if row["type"] == "credit" else -amount
            if money(found["balance"] or 0) + signed < 0:
                raise HTTPException(400, f"{label}: {found['name']} would have paid more than owed. Import the udhaar first.")
            key = f"{customer}|{row['date']}|{amount}|{row['type']}"
            if i not in allowed_twice and conn.execute(
                    "SELECT 1 FROM ledger_imports WHERE business_id=? AND entry_key=?", (business, key)).fetchone():
                raise HTTPException(409, f"{label} looks like one already imported ({found['name']}, {row['date']}, {amount}). "
                                         "Tick Happened twice if it is a second one.")
            udhaar.post(conn, business, customer, None, "opening" if row["type"] == "credit" else "payment", signed, user["id"],
                        f"Paper ledger, page {page_id}. {row.get('note', '')}".strip(), when=f"{row['date']} 12:00:00")
            conn.execute("INSERT INTO ledger_imports(business_id, entry_key, page_id, row_no, user_id, created_at) VALUES(?,?,?,?,?,?)",
                         (business, key, page_id, i, user["id"], shop_now()))
            rows[i] = {**row, "customer_id": customer, "imported": shop_now()}
        conn.execute("UPDATE ledger_pages SET rows=? WHERE id=?", (json.dumps(rows, ensure_ascii=False), page_id))
        audit.log(conn, user["id"], "import", "ledger page", page_id, {"entries": len(chosen)}, business_id=business)
    return _view(conn, user, _page(conn, user, page_id))

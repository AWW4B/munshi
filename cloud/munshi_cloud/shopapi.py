"""Endpoints behind the shop app's screens (docs/blueprint/03_SPECIFICATIONS.md section 2.2).

  Cloud-held (the shop agent is read-only by design, so Munshi keeps its own journal): settings, PIN, entries and approvals,
  credit-limit overrides, stock corrections.
  Read live from the shop computer through validated specs (not "questions": no query_log row, no quota): today, customers,
  ledger, stock, reports, money lists.

Every id-addressed route is scoped by the signed-in user's tenant, never by anything in the request body.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from datetime import date, datetime, timedelta
from functools import wraps

from aiohttp import web
from munshi_protocol import validate_spec

from . import catalogue, reads
from .permissions import can, roles_for
from .api import AICONFIG, ASSISTANT, POS, MESSAGING, SHOP, STORE, TENANT_ROLES, USER, TOKEN, _error, _json_body, requires
from .records import RECORDS
from .posport import AgentError, AgentUnavailable
from .llm import LLMError, LLMNotConfigured
from .devices.auth import DEVICES
from .messaging import normalise_phone
from .shopdata import MONEY_TABS

WRITERS = ("owner", "accountant", "salesman")
OWNER = ("owner",)
MAX_AMOUNT = 1_000_000_000
PIN_RE = re.compile(r"^\d{4}$")
ROLE_LABELS = {"owner": "Owner", "accountant": "Accountant", "salesman": "Salesman", "viewer": "Read-only"}


class Abort(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def endpoint(*roles: str):
    """Role check, plus a clean JSON error for Abort."""
    def decorator(handler):
        @requires(*roles)
        @wraps(handler)
        async def wrapper(request: web.Request):
            try:
                return await handler(request)
            except Abort as abort:
                return _error(abort.status, abort.message)
        return wrapper
    return decorator


def _visible(request: web.Request, rows: list[dict]) -> list[dict]:
    """The Munshi entries this person may see: all of them, or only the ones they recorded (permissions.entries.view_all)."""
    user = request[USER]
    return rows if can(user["role"], "entries.view_all") else [r for r in rows if r.get("user_id") == user["id"]]


def _tenant(request: web.Request) -> dict:
    return request.app[STORE].get_tenant(request[USER]["tenant_id"])


def _shop(request: web.Request) -> dict:
    wanted = request.query.get("shop_id")
    shop = next((s for s in request.app[STORE].shops_for_tenant(request[USER]["tenant_id"]) if not wanted or s["id"] == wanted), None)
    if shop is None:
        raise Abort(404, "Shop not found.")
    return shop


def _audit(request: web.Request, action: str, detail: dict) -> None:
    request.app[STORE].audit(action, detail, actor_id=request[USER]["id"], tenant_id=request[USER]["tenant_id"])


async def agent_reads(request: web.Request, specs: list[dict]) -> list[dict]:
    """Run validated specs against the shop's agent concurrently. Offline and agent errors become clean HTTP errors."""
    shop, hub = _shop(request), request.app[POS]
    clean = []
    for spec in specs:
        validated = validate_spec(spec)
        validated.pop("output_types")
        clean.append(validated)
    try:
        return list(await asyncio.gather(*(hub.query(shop["id"], spec) for spec in clean)))
    except AgentUnavailable:
        if hub.agent is None:
            raise Abort(503, OFFLINE)
        raise Abort(502, "The POS file Munshi was pointed at cannot be found or opened. Choose the POS again in the shop data settings.")
    except AgentError as exc:
        raise Abort(502, str(exc))


NO_ROWS = {"columns": [], "rows": []}
OFFLINE = "Your shop computer is offline. Make sure it is on and connected to the internet."


async def pos_reads(request: web.Request, specs: list[dict]) -> tuple[list[dict | None], dict]:
    """Like agent_reads, but a POS that cannot answer leaves every slot None and says why: pos is
    {"state": "ok" | "error" | "offline", "message": str | None}, so a screen can still show what Munshi itself holds."""
    try:
        return await agent_reads(request, specs), {"state": "ok", "message": None}
    except Abort as abort:
        if abort.status not in (502, 503):
            raise
        return [None] * len(specs), {"state": "offline" if abort.status == 503 else "error", "message": abort.message}


def _own_records(request: web.Request) -> bool:
    """True when the POS is Munshi's own records: what was recorded in Munshi is already in them, so it is listed once, from Munshi."""
    agent = request.app[POS].agent
    return agent is not None and (agent.state.get("source") or {}).get("kind") == "shop"


def _approval_item(e: dict, limit: float) -> dict:
    return {"id": e["id"], "by": e.get("username") or "-", "text": e["heard"] or e["note"] or "", "party": e["party"], "amount": e["total"], "limit": limit,
            "detail": ", ".join(" ".join(p for p in (f"{l['quantity']:g}" if isinstance(l.get("quantity"), (int, float)) else "", l.get("unit", ""), l["product"]) if p) for l in e["lines"])
                      or e["note"] or e["kind"],
            "when": e["created_at"]}


def _money(value, name: str, allow_zero=True) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 or value > MAX_AMOUNT or (not allow_zero and value == 0):
        raise Abort(400, f"{name} must be a number between {'0' if allow_zero else '1'} and {MAX_AMOUNT:,}.")
    return float(value)


# ================================================================== settings and PIN


def _settings_payload(request: web.Request) -> dict:
    shop, user = request.app[SHOP], request[USER]
    owner = user["id"] if user["role"] == "owner" else shop.owner_id(user["tenant_id"])
    return {**shop.settings(user["tenant_id"]), "pinSet": bool(owner and shop.has_pin(owner))}


@endpoint(*TENANT_ROLES)
async def get_settings(request: web.Request) -> web.Response:
    return web.json_response(_settings_payload(request))


@endpoint(*OWNER)
async def save_settings(request: web.Request) -> web.Response:
    body = await _json_body(request)
    request.app[SHOP].save_settings(request[USER]["tenant_id"], body)
    _audit(request, "settings.update", {"keys": sorted(k for k in body if isinstance(k, str))[:20]})
    return web.json_response(_settings_payload(request))


@endpoint(*OWNER)
async def set_pin(request: web.Request) -> web.Response:
    body, shop, user = await _json_body(request), request.app[SHOP], request[USER]
    pin = body.get("pin")
    if not isinstance(pin, str) or not PIN_RE.match(pin):
        raise Abort(400, "The PIN must be exactly four digits.")
    if shop.has_pin(user["id"]):
        verdict = shop.check_pin(user["id"], str(body.get("current_pin", "")))
        if verdict == "locked":
            raise Abort(423, "Too many wrong PINs. Try again in 15 minutes.")
        if verdict != "ok":
            raise Abort(403, "The current PIN is not right.")
    shop.set_pin(user["id"], pin)
    _audit(request, "pin.set", {})
    return web.json_response({"ok": True})


def _require_pin(request: web.Request, pin) -> None:
    verdict = request.app[SHOP].check_pin(request[USER]["id"], str(pin or ""))
    if verdict == "unset":
        raise Abort(409, "Set a PIN first (Settings, Team).")
    if verdict == "locked":
        raise Abort(423, "Too many wrong PINs. Try again in 15 minutes.")
    if verdict != "ok":
        raise Abort(403, "That PIN is not right.")


# ================================================================== entries and approvals

FIELD_KINDS = {"sale": "sale", "purchase": "purchase", "payment": "payment_received", "paid": "payment_made", "expense": "expense"}


def _draft_from_fields(request: web.Request, fields: dict) -> dict:
    kind = FIELD_KINDS.get(fields.get("type"))
    if kind is None:
        raise Abort(422, "To correct stock counts use Stock, Correct the stock count." if fields.get("type") == "stock" else "Choose what kind of entry this is.")
    text = lambda key, limit=120: str(fields.get(key) or "").strip()[:limit]  # noqa: E731

    def number(key, default=0.0):
        raw = fields.get(key)
        if raw in (None, ""):
            return default
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise Abort(400, f"{key} must be a number.")
        return _money(value, key)

    party, item = text("party"), text("item")
    lines = [{"product": item, "quantity": number("quantity", 1.0) or 1.0, "unit": text("unit", 30), "price": number("price")}] if item and kind in {"sale", "purchase"} else []
    amount = number("amount")
    if not lines and amount <= 0:
        raise Abort(422, "Add an amount, or an item with its price.")
    if lines and lines[0]["price"] <= 0 and amount <= 0:
        raise Abort(422, "Add the price for each item.")
    note = text("note", 300) or (text("method", 30) if kind in {"payment_received", "payment_made"} else "")
    return request.app[SHOP].create_draft(tenant_id=request[USER]["tenant_id"], shop_id=_shop(request)["id"], user_id=request[USER]["id"], kind=kind, party=party,
                                          lines=lines, amount=amount, on_credit=bool(fields.get("on_credit")) and kind == "sale", note=note, source="form", heard="", confidence=1.0)


@endpoint(*WRITERS)
async def draft_entry(request: web.Request) -> web.Response:
    from .assistant import draft_payload, draft_sentence

    body = await _json_body(request)
    if isinstance(body.get("text"), str) and body["text"].strip():
        out = await request.app[ASSISTANT].draft_from_text(user=request[USER], token=request[TOKEN], tenant=_tenant(request), shop=_shop(request), text=body["text"].strip()[:600])
        if out.get("status_code"):
            raise Abort(out["status_code"], out["answer"])
        return web.json_response(out["draft"])
    if isinstance(body.get("fields"), dict):
        draft = _draft_from_fields(request, body["fields"])
        language = request.app[SHOP].settings(request[USER]["tenant_id"]).get("answerLanguage")
        language = language if language in request.app[AICONFIG].languages else request.app[AICONFIG].default_language
        spoken = draft_sentence(draft, language, False)
        return web.json_response(draft_payload(draft, spoken, language))
    raise Abort(400, "Send text, or fields.")


def _mirror(request: web.Request, entry_id: str) -> None:
    """Copy an entry's current state into the shop's own records, so Today, reports and Ask read what was recorded in Munshi."""
    records, e = request.app.get(RECORDS), request.app[SHOP].entry(request[USER]["tenant_id"], entry_id)
    if records is None or e is None or e["status"] == "draft":
        return
    with records.db.tx() as c:
        party = None
        if e["party"].strip() and e["kind"] in ("sale", "payment_received"):      # customers are keyed by id in the records, so each named customer gets a row
            row = c.execute("SELECT id FROM customers WHERE name = ? AND deleted_at IS NULL", (e["party"],)).fetchone()
            party = row[0] if row else "cus_" + e["id"]
            if not row:
                c.execute("INSERT INTO customers (id, name, created_at, updated_at) VALUES (?,?,?,?)", (party, e["party"], e["created_at"], e["created_at"]))
        c.execute("INSERT OR REPLACE INTO entries (id, kind, party_id, party_name, amount, paid, note, status, source, created_by, created_at, confirmed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (e["id"], e["kind"], party, e["party"], e["total"], e["paid"], e["note"], e["status"], e["source"], e["user_id"], e["created_at"], e["confirmed_at"]))
        c.execute("DELETE FROM entry_items WHERE entry_id = ?", (e["id"],))
        c.executemany("INSERT INTO entry_items (entry_id, product_name, quantity, unit_price, line_total) VALUES (?,?,?,?,?)",
                      [(e["id"], l["product"], l["quantity"], l["price"], l["quantity"] * l["price"]) for l in e["lines"]])
        if party:
            _settle(c, request.app[SHOP].entries_for_party(request[USER]["tenant_id"], e["party"]))


def _settle(c, entries: list[dict]) -> None:
    """Every reader works out what a customer owes as sale amount minus paid, but Munshi records a payment received as an entry of
    its own. So the customer's payments settle their oldest credit sales first, and those sales' paid figures say so.
    shortcut: a payment larger than everything owed (an advance) is not carried in the records; the customer's ledger still shows it."""
    left = sum(e["total"] for e in entries if e["kind"] == "payment_received")
    for e in entries:                                                     # oldest first
        if e["kind"] == "sale":
            settled = e["paid"] + min(max(e["total"] - e["paid"], 0.0), left)
            left -= settled - e["paid"]
            c.execute("UPDATE entries SET paid = ? WHERE id = ?", (settled, e["id"]))


@endpoint(*WRITERS)
async def confirm_entry(request: web.Request) -> web.Response:
    shop, user = request.app[SHOP], request[USER]
    entry = shop.entry(user["tenant_id"], request.match_info["entry_id"])
    if entry is None:
        batch = shop.batch_entries(user["tenant_id"], request.match_info["entry_id"])     # a scanned page: several drafts under one id
        if not batch:
            raise Abort(404, "Entry not found.")
        keep = (await _json_body(request)).get("keep")
        wanted = {str(k) for k in keep} if isinstance(keep, list) else {e["id"] for e in batch}
        limit, saved = shop.settings(user["tenant_id"])["approvalLimit"], 0
        for e in batch:
            if e["id"] in wanted:
                shop.confirm(user["tenant_id"], e["id"], user, limit)
                _mirror(request, e["id"])
                saved += 1
            else:
                shop.set_status(user["tenant_id"], e["id"], "cancelled", allowed_from=("draft",))
        _audit(request, "entry.confirm", {"scan": request.match_info["entry_id"], "kind": "scan", "total": sum(e["total"] for e in batch if e["id"] in wanted), "count": saved, "status": "confirmed"})
        return web.json_response({"ok": True, "status": "confirmed", "count": saved})
    if entry["status"] != "draft":
        raise Abort(409, "This entry was already handled.")
    done = shop.confirm(user["tenant_id"], entry["id"], user, shop.settings(user["tenant_id"])["approvalLimit"])
    _mirror(request, entry["id"])
    _audit(request, "entry.confirm", {"entry_id": entry["id"], "kind": entry["kind"], "total": entry["total"], "status": done["status"]})
    return web.json_response({"ok": True, "status": done["status"]})


@endpoint(*WRITERS)
async def undo_entry(request: web.Request) -> web.Response:
    shop, user = request.app[SHOP], request[USER]
    window = shop.settings(user["tenant_id"])["undoMinutes"] * 60
    verdict = shop.undo(user["tenant_id"], request.match_info["entry_id"], window)
    if verdict == "missing":
        raise Abort(404, "Entry not found.")
    if verdict == "state":
        raise Abort(409, "Only a saved entry can be undone.")
    if verdict == "late":
        raise Abort(409, "The time to undo this has passed.")
    _mirror(request, request.match_info["entry_id"])
    _audit(request, "entry.undo", {"entry_id": request.match_info["entry_id"]})
    return web.json_response({"ok": True})


@endpoint(*TENANT_ROLES)
async def list_approvals(request: web.Request) -> web.Response:
    shop, tenant_id = request.app[SHOP], request[USER]["tenant_id"]
    limit = shop.settings(tenant_id)["approvalLimit"]
    return web.json_response({"items": [_approval_item(e, limit) for e in _visible(request, shop.approvals(tenant_id))]})


@endpoint(*OWNER)
async def decide_approval(request: web.Request) -> web.Response:
    body, shop, user = await _json_body(request), request.app[SHOP], request[USER]
    decision = body.get("decision")
    if decision not in {"approve", "reject"}:
        raise Abort(400, "decision must be approve or reject.")
    entry = shop.set_status(user["tenant_id"], request.match_info["entry_id"], "confirmed" if decision == "approve" else "rejected", by=user["id"],
                            allowed_from=("awaiting_approval",))
    if entry is None:
        raise Abort(404, "Nothing is waiting for approval under that id.")
    _mirror(request, entry["id"])
    _audit(request, f"entry.{decision}", {"entry_id": entry["id"], "total": entry["total"]})
    return web.json_response({"ok": True})


@endpoint(*TENANT_ROLES)
async def list_entries(request: web.Request) -> web.Response:
    kind = request.query.get("kind", "sales")
    if kind not in MONEY_TABS:
        raise Abort(400, "kind must be sales, purchases, payments or expenses.")
    sees_all = can(request[USER]["role"], "entries.view_all")
    if kind in {"purchases", "expenses"} and not can(request[USER]["role"], "reports.view"):
        raise Abort(403, "Not allowed.")
    shop, tenant_id = request.app[SHOP], request[USER]["tenant_id"]
    pos, state = None, {"state": "ok", "message": None}
    if kind in {"sales", "purchases"} and sees_all:          # POS rows carry no Munshi user, so they cannot be "your own"
        (pos,), state = await pos_reads(request, [reads.spec_sales_list() if kind == "sales" else reads.spec_purchases_list()])
        pos = None if _own_records(request) else pos
    rows, records = _visible(request, shop.entries(tenant_id, MONEY_TABS[kind], limit=100 if sees_all else 1000)), request.app.get(RECORDS)
    if kind == "sales" and records is not None and _own_records(request):      # payments received settle sales in the shop's own records (_settle)
        with records.db.reader() as c:
            settled = dict(c.execute("SELECT id, paid FROM entries WHERE kind = 'sale'").fetchall())
        rows = [{**r, "paid": settled.get(r["id"], r["paid"])} for r in rows]
    return web.json_response({"items": reads.entries(kind, pos, rows), "pos": state})


# ================================================================== customers


def _customer_name(request: web.Request) -> str:
    name = reads.name_from_key(request.match_info["customer_id"]).strip()
    if not name:
        raise Abort(400, "Unknown customer.")
    return name


def _customer_list(request: web.Request, people: dict | None) -> list[dict]:
    """POS customers when the POS answered, plus anyone known only from Munshi's own entries."""
    shop, tenant_id = request.app[SHOP], request[USER]["tenant_id"]
    limits = shop.credit_limits(tenant_id)
    local = reads.local_customers(shop.party_entries(tenant_id), limits, reads.shop_today())
    if people is None:
        return local
    return reads.merge_customers(reads.customers(people, limits, shop.opted_out(tenant_id), normalise_phone), local)


@endpoint(*TENANT_ROLES)
async def get_customers(request: web.Request) -> web.Response:
    (people,), state = await pos_reads(request, [reads.spec_customers()])
    return web.json_response({"list": _customer_list(request, people), "partial": state["state"] != "ok", "pos": state})


@endpoint(*TENANT_ROLES)
async def get_ledger(request: web.Request) -> web.Response:
    shop, name = request.app[SHOP], _customer_name(request)
    if _own_records(request):           # the POS is Munshi's own records: its sales are the Munshi entries below, so they are listed once
        sales, state = None, {"state": "ok", "message": None}
    else:
        (sales,), state = await pos_reads(request, [reads.spec_ledger(name)])
    sales = sales or {"columns": ["order_code", "sale_date", "total", "paid", "due"], "rows": []}
    return web.json_response({"ledger": reads.ledger(sales, shop.entries_for_party(request[USER]["tenant_id"], name)), "partial": state["state"] != "ok", "pos": state})


@endpoint(*OWNER)
async def set_credit_limit(request: web.Request) -> web.Response:
    body, shop = await _json_body(request), request.app[SHOP]
    limit = _money(body.get("limit"), "The limit")
    _require_pin(request, body.get("pin"))
    key = request.match_info["customer_id"]
    shop.set_credit_limit(request[USER]["tenant_id"], key, reads.name_from_key(key), limit, request[USER]["id"])
    _audit(request, "customer.credit_limit", {"customer": reads.name_from_key(key), "limit": limit})
    return web.json_response({"ok": True})


# ================================================================== stock


@endpoint(*TENANT_ROLES)
async def get_stock(request: web.Request) -> web.Response:
    [stock_result], state = await pos_reads(request, [reads.spec_stock()])
    [expiring_result], _ = await pos_reads(request, [reads.spec_expiring()])      # batches with expiry dates are optional: a POS without them still shows its stock
    out = reads.stock(stock_result or NO_ROWS, expiring_result or NO_ROWS, request.app[SHOP].pending_adjustments(request[USER]["tenant_id"]))
    return web.json_response({**out, "pos": state})


@endpoint(*roles_for("stock.adjust"))
async def adjust_stock(request: web.Request) -> web.Response:
    body = await _json_body(request)
    product, change = body.get("product_id"), body.get("change")
    if not isinstance(product, str) or not product.strip() or len(product) > 120:
        raise Abort(400, "Choose a product.")
    if isinstance(change, bool) or not isinstance(change, (int, float)) or not math.isfinite(change) or change == 0 or abs(change) > MAX_AMOUNT:
        raise Abort(400, "Say how much the count changed by (not zero).")
    adjustment = request.app[SHOP].adjust_stock(request[USER]["tenant_id"], request[USER]["id"], product.strip(), float(change), str(body.get("reason", ""))[:200])
    _audit(request, "stock.adjust", {"product": adjustment["product"], "change": adjustment["change"]})
    return web.json_response({"ok": True})


# ================================================================== today, setup, reports


async def _setup_steps(request: web.Request, shop_row: dict) -> list[dict]:
    flags = request.app[SHOP].setup_flags(request[USER]["tenant_id"])
    messaging = request.app.get(MESSAGING)
    return [
        {"id": "pc", "label": "Connect your shop computer", "done": await request.app[POS].is_online(shop_row["id"]), "route": "settings/connections"},
        {"id": "wa", "label": "Connect WhatsApp", "done": bool(messaging and messaging.configured), "route": "settings/connections"},
        {"id": "team", "label": "Add your team", "done": flags["team"], "route": "settings/team"},
        {"id": "import", "label": "Bring in your old records", "done": flags["import"], "route": "import"},
    ]


@endpoint(*TENANT_ROLES)
async def get_setup(request: web.Request) -> web.Response:
    return web.json_response({"steps": await _setup_steps(request, _shop(request))})


@endpoint(*TENANT_ROLES)
async def get_today(request: web.Request) -> web.Response:
    """Each section stands on its own: with the POS down, the sections it feeds are null and the rest still arrive."""
    shop_row, shop, tenant_id = _shop(request), request.app[SHOP], request[USER]["tenant_id"]
    (sales, receivable, low, people), state = await pos_reads(request, [reads.catalogue_spec("sales_today"), reads.catalogue_spec("total_receivables"),
                                                                        reads.catalogue_spec("low_stock"), reads.spec_customers()])
    [expiring], _ = await pos_reads(request, [reads.catalogue_spec("expiring_soon")])         # optional: a POS without expiry dates still has a Today page
    expiring = expiring or NO_ROWS
    limit = shop.settings(tenant_id)["approvalLimit"]
    out = {"pos": state, "sales": None, "receivable": None, "lowStock": None, "expiring": None,
           "customers": _customer_list(request, people),
           "approvals": {"items": [_approval_item(e, limit) for e in _visible(request, shop.approvals(tenant_id))]},
           "setup": {"steps": await _setup_steps(request, shop_row)}}
    if not can(request[USER]["role"], "reports.view"):          # a cashier gets the counter's to-dos, never the shop's totals
        if state["state"] == "ok":
            out["lowStock"] = {"count": len(low["rows"]), "items": reads.rows_as_dicts(low)[:5]}
            out["expiring"] = {"count": len(expiring["rows"]), "items": reads.rows_as_dicts(expiring)[:5]}
        return web.json_response(out)
    if state["state"] == "ok":
        s, r = (reads.rows_as_dicts(sales) or [{}])[0], (reads.rows_as_dicts(receivable) or [{}])[0]
        out.update({"sales": {"total": reads.num(s.get("total_sales")), "count": int(reads.num(s.get("number_of_sales"))), "credit": reads.num(s.get("on_credit"))},
                    "receivable": {"total": reads.num(r.get("total_owed")), "over60": reads.num(r.get("owed_over_60_days"))},
                    "lowStock": {"count": len(low["rows"]), "items": reads.rows_as_dicts(low)[:5]},
                    "expiring": {"count": len(expiring["rows"]), "items": reads.rows_as_dicts(expiring)[:5]}})
    return web.json_response(out)


@endpoint(*TENANT_ROLES)
async def get_status(request: web.Request) -> web.Response:
    """The urgent states the console keeps on screen until they are resolved. Cheap: no POS query."""
    shop_row, shop, user = _shop(request), request.app[SHOP], request[USER]
    devices = request.app.get(DEVICES)
    phones = len(devices.pending_for_shop(shop_row["id"])) if devices is not None and user["role"] == "owner" else None
    return web.json_response({"shopComputer": {"online": await request.app[POS].is_online(shop_row["id"])},
                              "approvals": len(_visible(request, shop.approvals(user["tenant_id"]))), "phonesWaiting": phones, "checkedAt": time.time()})


def _day(request: web.Request) -> date:
    today, raw = reads.shop_today(), request.query.get("date")
    if not raw:
        return today
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        raise Abort(400, "date must look like 2026-11-17.")
    if day > today or (today - day).days > 3650:
        raise Abort(400, "Choose a day from the last ten years, up to today.")
    return day


@endpoint(*TENANT_ROLES)
async def get_daybook(request: web.Request) -> web.Response:
    day, sees_all = _day(request), can(request[USER]["role"], "entries.view_all")
    (sales, purchases), state = await pos_reads(request, [reads.spec_sales_on(day), reads.spec_purchases_on(day)])
    if _own_records(request) or not sees_all:
        sales = purchases = None
    start = datetime(day.year, day.month, day.day).timestamp()
    cloud_rows = request.app[SHOP].entries_between(request[USER]["tenant_id"], start, (datetime(day.year, day.month, day.day) + timedelta(days=1)).timestamp())
    return web.json_response({**reads.daybook(day, sales, purchases, _visible(request, cloud_rows)), "partial": state["state"] != "ok", "pos": state, "ownOnly": not sees_all})


@endpoint(*roles_for("reports.view"))
async def get_reports(request: web.Request) -> web.Response:
    period = "last" if request.query.get("period") == "last" else "this"
    shop, tenant_id = request.app[SHOP], request[USER]["tenant_id"]
    today = reads.shop_today()
    specs = [catalogue.build("sales_last_month" if period == "last" else "sales_this_month", {}), catalogue.build("sales_last_month", {}), reads.spec_top_products(period),
             reads.spec_daily_sales(), reads.spec_stock(), reads.spec_last_sold(), reads.spec_customers(), reads.spec_sales_same_days_last_month(today)]
    got, state = await pos_reads(request, specs)
    current, previous, top, daily, stock_rows, last_sold, people, same_days = [g or NO_ROWS for g in got]
    [expiring], _ = await pos_reads(request, [reads.spec_expiring()])                 # optional, as on the Stock page
    expiring = expiring or NO_ROWS
    cur, prev = (reads.rows_as_dicts(current) or [{}])[0], (reads.rows_as_dicts(previous) or [{}])[0]
    same = (reads.rows_as_dicts(same_days) or [{}])[0]
    same_total = None if period == "last" else reads.num(same.get("total_sales"))
    customer_list = reads.customers(people, shop.credit_limits(tenant_id), shop.opted_out(tenant_id), normalise_phone)
    shaped_stock = reads.stock(stock_rows, expiring, {})
    return web.json_response({
        "pos": state,
        "sales": {"current": reads.num(cur.get("total_sales")), "previous": None if period == "last" else reads.num(prev.get("total_sales")),
                  "sameDaysPrevious": same_total, "daysSoFar": None if period == "last" else today.day,
                  "count": int(reads.num(cur.get("number_of_sales"))), "credit": reads.num(cur.get("on_credit"))},
        "topProducts": [{"name": r["product_name"], "value": reads.num(r["sales_value"]), "quantity": reads.num(r["quantity_sold"])} for r in reads.rows_as_dicts(top)],
        "daily": reads.daily(daily, today),
        "slow": reads.slow_movers(stock_rows, last_sold, today),
        "insights": reads.insights(customer_list=customer_list, expiring_rows=shaped_stock["expiring"]["rows"], low_count=len(shaped_stock["low"]["rows"]),
                                   current=reads.num(cur.get("total_sales")) if period == "this" else 0.0,
                                   previous=same_total or None, today=today) if period == "this" else [],
    })


@endpoint(*TENANT_ROLES)
async def explain(request: web.Request) -> web.Response:
    body = await _json_body(request)
    text = str(body.get("text", "")).strip()
    if not text or len(text) > 800:
        raise Abort(400, "Send the sentence to explain (up to 800 characters).")
    try:
        said = await request.app[ASSISTANT].explain(user=request[USER], token=request[TOKEN], tenant=_tenant(request), text=text, language=body.get("language"))
    except LLMNotConfigured:
        raise Abort(501, "Explanations need the AI assistant, which is not set up yet.")
    except LLMError:
        raise Abort(503, "The assistant is busy. Please try again shortly.")
    return web.json_response({"text": said})


def add_shop_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/settings", get_settings)
    r.add_post("/api/settings", save_settings)
    r.add_post("/api/pin", set_pin)
    r.add_post("/api/entries/draft", draft_entry)
    r.add_post("/api/entries/{entry_id}/confirm", confirm_entry)
    r.add_post("/api/entries/{entry_id}/undo", undo_entry)
    r.add_get("/api/entries", list_entries)
    r.add_get("/api/approvals", list_approvals)
    r.add_post("/api/approvals/{entry_id}", decide_approval)
    r.add_get("/api/customers", get_customers)
    r.add_get("/api/customers/{customer_id}", get_ledger)
    r.add_post("/api/customers/{customer_id}/credit-limit", set_credit_limit)
    r.add_get("/api/stock", get_stock)
    r.add_post("/api/stock/adjust", adjust_stock)
    r.add_get("/api/setup", get_setup)
    r.add_get("/api/today", get_today)
    r.add_get("/api/status", get_status)
    r.add_get("/api/daybook", get_daybook)
    r.add_get("/api/reports", get_reports)
    r.add_post("/api/explain", explain)

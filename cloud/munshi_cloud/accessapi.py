"""The AI assistant is a paid feature, switched on per shop by an admin.

Every shop starts with the assistant off (entitlements.py). The owner asks for it from the shop computer's Ask page or the phone's talk
screen; an admin approves or denies in the staff console; approval is a tenant-level `allow` override for `ask` and `voice` and
revoking it removes those overrides. Every step is written to the audit log.

Where each piece runs:

  shop computer (role hub)   GET  /api/ai-access            the owner's app asks "am I approved?"; forwarded to the server with the agent token
                             POST /api/ai-access/request    "Request AI access" with an optional note; forwarded the same way
  Munshi server (role cloud) GET  /api/agent/access          the same two calls as the shop computer's agent
                             POST /api/agent/access/request
                             GET  /api/admin/access-requests     staff and admins: pending first, then approved shops
                             POST /api/admin/access-requests/{id}/approve | /deny      admin only
                             POST /api/admin/access/{tenant_id}/revoke                  admin only
  (the same /api/ai-access routes also work on the server itself, for an owner signed in there)

Status is one of: none | pending | approved | denied. When the model proxy refuses a call it answers 403 {"code": "ai_not_approved"}.
"""

from __future__ import annotations

import os
import time
import uuid

import aiohttp
from aiohttp import web

from . import entitlements
from .agentproxy import _authenticate
from .api import LIMITER, SHOP, STORE, TENANT_ROLES, USER, _error, _json_body, requires

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_access_requests (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, shop_id TEXT NOT NULL, username TEXT, note TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending','approved','denied','revoked')), requested_at REAL NOT NULL,
    decided_at REAL, decided_by TEXT, decision_note TEXT);
CREATE INDEX IF NOT EXISTS ai_access_requests_shop ON ai_access_requests(shop_id, requested_at);
CREATE INDEX IF NOT EXISTS ai_access_requests_status ON ai_access_requests(status, requested_at);
"""
MAX_NOTE = 300
NOT_LINKED = "Link this computer to your Munshi account first (Settings, Shop computer link)."


# ---------------------------------------------------------------------------- the rules (cloud)
def _latest(store, shop_id: str) -> dict | None:
    return store._one("SELECT * FROM ai_access_requests WHERE shop_id = ? ORDER BY requested_at DESC LIMIT 1", (shop_id,))


def status_for(store, tenant_id: str, shop_id: str) -> dict:
    """What the owner is shown. Approval is whatever the entitlements say right now, so an approval granted or revoked by any route is honoured."""
    last = _latest(store, shop_id)
    if entitlements.allowed(store, "ask", tenant_id, shop_id):
        return {"status": "approved", "note": (last or {}).get("note"), "requested_at": (last or {}).get("requested_at"),
                "decided_at": (last or {}).get("decided_at") if last and last["status"] == "approved" else None, "decision_note": None}
    if last and last["status"] in ("pending", "denied"):
        return {"status": last["status"], "note": last["note"], "requested_at": last["requested_at"], "decided_at": last["decided_at"], "decision_note": last["decision_note"]}
    return {"status": "none", "note": None, "requested_at": None, "decided_at": (last or {}).get("decided_at"),
            "decision_note": "AI access was turned off for this shop." if last and last["status"] in ("approved", "revoked") else None}


def create_request(store, tenant_id: str, shop_id: str, username: str | None, note: str | None) -> dict:
    current = status_for(store, tenant_id, shop_id)
    if current["status"] in ("approved", "pending"):
        return current
    row = {"id": "acc_" + uuid.uuid4().hex[:16], "tenant_id": tenant_id, "shop_id": shop_id, "username": (username or "")[:64] or None,
           "note": (note or "").strip()[:MAX_NOTE] or None, "status": "pending", "requested_at": time.time()}
    with store._tx() as c:
        c.execute("INSERT INTO ai_access_requests (id, tenant_id, shop_id, username, note, status, requested_at) VALUES (:id,:tenant_id,:shop_id,:username,:note,:status,:requested_at)", row)
    store.audit("ai_access.request", {"shop_id": shop_id, "request_id": row["id"], "note": row["note"]}, actor_id=None, tenant_id=tenant_id)
    return status_for(store, tenant_id, shop_id)


def decide(store, request_id: str, approve: bool, by: str, decision_note: str | None = None) -> dict | None:
    """Approve or deny a pending request. Returns the request, or None when it is not pending."""
    row = store._one("SELECT * FROM ai_access_requests WHERE id = ?", (request_id,))
    if row is None or row["status"] != "pending":
        return None
    status = "approved" if approve else "denied"
    with store._tx() as c:
        done = c.execute("UPDATE ai_access_requests SET status = ?, decided_at = ?, decided_by = ?, decision_note = ? WHERE id = ? AND status = 'pending'",
                         (status, time.time(), by, (decision_note or "").strip()[:MAX_NOTE] or None, request_id)).rowcount
    if not done:
        return None
    if approve:
        entitlements.approve_ai(store, row["tenant_id"], by)
    store.audit("ai_access.approve" if approve else "ai_access.deny", {"request_id": request_id, "shop_id": row["shop_id"], "note": decision_note}, actor_id=by, tenant_id=row["tenant_id"])
    return store._one("SELECT * FROM ai_access_requests WHERE id = ?", (request_id,))


# ---------------------------------------------------------------------------- the Munshi server: the shop computer's agent
async def agent_status(request: web.Request) -> web.Response:
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    return web.json_response(status_for(request.app[STORE], agent["tenant_id"], agent["shop_id"]))


async def agent_request(request: web.Request) -> web.Response:
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not await request.app[LIMITER].allow(f"agent-access:{agent['id']}", 10, 3600):
        return _error(429, "Too many requests. Try again later.")
    body = await _json_body(request)
    return web.json_response(create_request(request.app[STORE], agent["tenant_id"], agent["shop_id"], str(body.get("username") or ""), str(body.get("note") or "")))


# ---------------------------------------------------------------------------- the owner's app (shop computer or server)
def _link() -> tuple[str, dict] | None:
    base, agent_id, token = (os.environ.get(k, "").strip() for k in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"))
    return (base.rstrip("/"), {"X-Munshi-Agent": agent_id, "Authorization": f"Bearer {token}"}) if base and agent_id and token else None


async def _ask_server(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    base, headers = _link()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.request(method, base + path, json=body, headers=headers) as resp:
                try:
                    data = await resp.json()
                except (aiohttp.ContentTypeError, ValueError):
                    data = {}
                return resp.status, data if isinstance(data, dict) else {}
    except (aiohttp.ClientError, TimeoutError):
        return 502, {"error": "Could not reach Munshi. Check the internet connection and try again."}


def _shop_of(request: web.Request) -> dict | None:
    shops = request.app[STORE].shops_for_tenant(request[USER]["tenant_id"])
    return shops[0] if shops else None


@requires(*TENANT_ROLES)
async def my_status(request: web.Request) -> web.Response:
    if request.app[SHOP].role == "cloud":
        shop = _shop_of(request)
        return web.json_response(status_for(request.app[STORE], request[USER]["tenant_id"], shop["id"]) if shop else {"status": "none"})
    if _link() is None:
        return web.json_response({"status": "none", "linked": False, "note": None, "requested_at": None, "decided_at": None, "decision_note": None})
    code, data = await _ask_server("GET", "/api/agent/access")
    if code != 200:
        return _error(502, data.get("error") or "Could not check AI access with Munshi.")
    return web.json_response({**data, "linked": True})


@requires("owner")
async def my_request(request: web.Request) -> web.Response:
    user, body = request[USER], await _json_body(request)
    note = str(body.get("note") or "")[:MAX_NOTE]
    cloud = request.app[SHOP].role == "cloud"
    if not cloud and _link() is None:
        return web.json_response({"error": NOT_LINKED, "code": "not_linked"}, status=409)
    if not await request.app[LIMITER].allow(f"ai-access:{user['id']}", 10, 3600):
        return _error(429, "Too many requests. Try again later.")
    if cloud:
        shop = _shop_of(request)
        if shop is None:
            return _error(404, "Shop not found.")
        return web.json_response(create_request(request.app[STORE], user["tenant_id"], shop["id"], user["username"], note))
    code, data = await _ask_server("POST", "/api/agent/access/request", {"note": note, "username": user["username"]})
    if code != 200:
        return _error(502 if code >= 500 else code, data.get("error") or "Munshi could not take the request.")
    return web.json_response({**data, "linked": True})


# ---------------------------------------------------------------------------- the staff console
def _view(store, row: dict, names: dict) -> dict:
    tid = row["tenant_id"]
    if tid not in names:
        names[tid] = store.get_tenant(tid) or {}
    shop = store._one("SELECT name FROM shops WHERE id = ?", (row["shop_id"],)) or {}
    return {"id": row["id"], "tenant_id": tid, "tenant": names[tid].get("name", tid), "shop_id": row["shop_id"], "shop": shop.get("name"), "owner": row["username"], "note": row["note"],
            "status": row["status"], "requested_at": row["requested_at"], "decided_at": row["decided_at"], "decided_by": row["decided_by"], "decision_note": row["decision_note"]}


@requires("staff", "admin")
async def list_requests(request: web.Request) -> web.Response:
    store, names = request.app[STORE], {}
    items = [_view(store, r, names) for r in store._all("SELECT * FROM ai_access_requests ORDER BY requested_at DESC LIMIT 500")]
    pending = sorted((i for i in items if i["status"] == "pending"), key=lambda i: i["requested_at"])      # the longest wait first
    approved = []
    for tenant in store.list_tenants():             # approved = what the entitlements say, however it was granted
        overrides = entitlements.active_ai_overrides(store, tenant["id"])
        if not overrides:
            continue
        last = next((i for i in items if i["tenant_id"] == tenant["id"] and i["status"] == "approved"), None)
        approved.append({"tenant_id": tenant["id"], "tenant": tenant["name"], "owner": (last or {}).get("owner"),
                         "approved_at": (last or {}).get("decided_at") or max(o["created_at"] for o in overrides), "approved_by": (last or {}).get("decided_by")})
    return web.json_response({"pending": pending, "approved": approved, "decided": [i for i in items if i["status"] != "pending"][:100]})


async def _decision(request: web.Request, approve: bool) -> web.Response:
    store, body = request.app[STORE], await _json_body(request)
    row = decide(store, request.match_info["request_id"], approve, request[USER]["id"], str(body.get("note") or ""))
    if row is None:
        return _error(404, "That request is not waiting for a decision.")
    return web.json_response(_view(store, row, {}))


@requires("admin")
async def approve(request: web.Request) -> web.Response:
    return await _decision(request, True)


@requires("admin")
async def deny(request: web.Request) -> web.Response:
    return await _decision(request, False)


@requires("admin")
async def revoke(request: web.Request) -> web.Response:
    store, tenant_id = request.app[STORE], request.match_info["tenant_id"]
    if store.get_tenant(tenant_id) is None:
        return _error(404, "Customer not found.")
    done = entitlements.revoke_ai(store, tenant_id, request[USER]["id"])
    if not done:
        return _error(404, "This customer has no AI approval to revoke.")
    with store._tx() as c:
        c.execute("UPDATE ai_access_requests SET status = 'revoked' WHERE tenant_id = ? AND status = 'approved'", (tenant_id,))
    store.audit("ai_access.revoke", {"tenant_id": tenant_id}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    return web.json_response({"revoked": done})


def add_access_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/ai-access", my_status)
    r.add_post("/api/ai-access/request", my_request)
    if app[SHOP].role != "cloud":
        return
    app[STORE].extend(SCHEMA)
    r.add_get("/api/agent/access", agent_status)
    r.add_post("/api/agent/access/request", agent_request)
    r.add_get("/api/admin/access-requests", list_requests)
    r.add_post("/api/admin/access-requests/{request_id}/approve", approve)
    r.add_post("/api/admin/access-requests/{request_id}/deny", deny)
    r.add_post("/api/admin/access/{tenant_id}/revoke", revoke)

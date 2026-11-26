"""The owner's account screens: team and invitations, activity, plan, connections, and the data export / delete controls."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime

from aiohttp import web

from .permissions import roles_for
from .api import ASSISTANT, CLOUD_AUTH, LIMITER, MESSAGING, SHOP, STORE, TELEMETRY, TENANT_ROLES, USER, _error, _json_body
from .messaging import normalise_phone
from .reminders import shop_display_name
from .security import MAX_USERNAME_LENGTH, MIN_PASSWORD_LENGTH, hash_password, hash_token, new_enrollment_code
from .shopapi import OWNER, Abort, _audit, _require_pin, _shop, _tenant, endpoint
from .shopdata import ENTRY_LABELS

ROLE_IDS = {"Salesman": "salesman", "Accountant": "accountant", "Read-only": "viewer"}
ROLE_LABELS = {"owner": "Owner", "accountant": "Accountant", "salesman": "Salesman", "viewer": "Read-only"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def display_phone(digits: str | None) -> str:
    if digits and len(digits) == 12 and digits.startswith("92"):
        return f"+92 {digits[2:5]} {digits[5:]}"
    return digits or "-"


def plans() -> list[dict]:
    """Plan names and monthly prices from MUNSHI_PLANS (a JSON list). Prices are a business decision, so there is no built-in tariff."""
    try:
        parsed = json.loads(os.environ.get("MUNSHI_PLANS", ""))
        return [{"name": str(p["name"]), "price": float(p.get("price", 0))} for p in parsed if isinstance(p, dict) and "name" in p]
    except (json.JSONDecodeError, TypeError, ValueError):
        return [{"name": "Pilot", "price": 0.0}]


def plan_price(plan_name: str) -> float:
    return next((p["price"] for p in plans() if p["name"].lower() == (plan_name or "").lower()), 0.0)


# ================================================================== team


@endpoint(*roles_for("team.view"))
async def list_team(request: web.Request) -> web.Response:
    store, shop, tenant_id = request.app[STORE], request.app[SHOP], request[USER]["tenant_id"]
    items = [{"id": u["id"], "name": u["display_name"] or u["username"], "role": ROLE_LABELS[u["role"]], "phone": display_phone(u["phone"]),
              "status": "Active" if u["active"] else "Disabled", "last_active": u["last_active"]} for u in store.tenant_users(tenant_id)]
    for inv in shop.invites(tenant_id):
        if inv["status"] == "pending" and inv["expires_at"] > time.time():
            items.append({"id": inv["id"], "name": display_phone(inv["phone"]), "role": ROLE_LABELS[inv["role"]], "phone": display_phone(inv["phone"]), "status": "Invited", "last_active": None})
    return web.json_response({"items": items})


@endpoint(*OWNER)
async def invite(request: web.Request) -> web.Response:
    body, shop, user = await _json_body(request), request.app[SHOP], request[USER]
    role = ROLE_IDS.get(body.get("role"))
    phone = normalise_phone(body.get("phone") if isinstance(body.get("phone"), str) else None)
    if role is None:
        raise Abort(400, "Choose Salesman, Accountant or Read-only.")
    if phone is None:
        raise Abort(400, "Enter a Pakistani mobile number such as 0300 1234567.")
    tenant_id = user["tenant_id"]
    code = new_enrollment_code()
    shop.supersede_invites(tenant_id, phone)
    shop.invite(tenant_id, phone, role, user["id"], hash_token(code))
    provider = request.app[MESSAGING]
    status, error = "waiting_setup", None
    if provider.configured:
        result = await provider.send_invite(phone, shop_display_name(request.app, tenant_id, _shop(request)), code, "ur")
        status, error = ("sent", None) if result.ok else ("not_sent", result.error)
    _audit(request, "team.invite", {"role": role, "status": status})
    out = {"ok": True, "status": status}
    if status != "sent":
        out.update(code=code, hint="Give this one-time code to your team member. It works for 7 days.")   # shown to the owner only when WhatsApp could not deliver it
    if error:
        out["error"] = error
    return web.json_response(out)


async def join(request: web.Request) -> web.Response:
    """Public: a team member redeems an invitation code and chooses their own username and password."""
    if not await request.app[LIMITER].allow(f"join:{request.remote}", 10, 60):
        return _error(429, "Too many attempts. Wait a minute.")
    body, shop, store = await _json_body(request), request.app[SHOP], request.app[STORE]
    code, username, password = str(body.get("code", ""))[:32], str(body.get("username", "")).strip(), str(body.get("password", ""))
    if not 3 <= len(username) <= MAX_USERNAME_LENGTH or len(password) < MIN_PASSWORD_LENGTH:
        return _error(400, f"Username must be 3-{MAX_USERNAME_LENGTH} characters and the password at least {MIN_PASSWORD_LENGTH}.")
    invite_row = shop.find_invite(hash_token(code.strip().upper()))
    if invite_row is None:
        return _error(401, "That invitation code is not valid or has expired.")
    if store.user_by_username(username):
        return _error(409, "That username is taken.")
    import asyncio

    if CLOUD_AUTH in request.app:       # a shop computer keeps no passwords: the account is made on the Munshi server and only shadowed here
        return await _join_through_cloud(request, invite_row, username, password, str(body.get("name", "")).strip()[:80])
    created = store.create_user(invite_row["tenant_id"], username, await asyncio.to_thread(hash_password, password), invite_row["role"])
    store.set_user_profile(created["id"], invite_row["phone"], str(body.get("name", "")).strip()[:80] or None)
    shop.use_invite(invite_row["id"])
    store.audit("team.join", {"user_id": created["id"], "role": invite_row["role"]}, actor_id=created["id"], tenant_id=invite_row["tenant_id"])
    return web.json_response({"ok": True}, status=201)


async def _join_through_cloud(request: web.Request, invite_row: dict, username: str, password: str, name: str) -> web.Response:
    import aiohttp

    from .cloudauth import NOT_A_PASSWORD
    from .hub.pos import LINK

    link, store, shop = request.app.get(LINK), request.app[STORE], request.app[SHOP]
    if link is None or not link.linked:
        return _error(503, "This shop computer is not linked to Munshi yet. The owner should sign in on it first.")
    headers = {"Authorization": f"Bearer {link.data['token']}", "X-Munshi-Agent": link.data["agent_id"]}
    payload = {"username": username, "password": password, "role": invite_row["role"], "phone": invite_row["phone"], "name": name}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.post(link.data["cloud_url"] + "/api/agent/team/member", json=payload, headers=headers) as resp:
                data = await resp.json(content_type=None)
                status = resp.status
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return _error(503, "Munshi could not reach the server. Check this computer's internet connection and try again.")
    if status != 201 or not isinstance(data, dict) or not data.get("user_id"):
        return _error(status if status >= 400 else 502, (data.get("error") if isinstance(data, dict) else None) or "Munshi could not add this person.")
    with store._tx() as c:
        c.execute("INSERT INTO users (id, tenant_id, username, password_hash, role, active, failed_logins, locked_until, created_at, phone, display_name) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (data["user_id"], invite_row["tenant_id"], username, NOT_A_PASSWORD, invite_row["role"], 1, 0, 0, time.time(), invite_row["phone"], name or None))
    shop.use_invite(invite_row["id"])
    store.audit("team.join", {"user_id": data["user_id"], "role": invite_row["role"], "via": "munshi-server"}, actor_id=data["user_id"], tenant_id=invite_row["tenant_id"])
    return web.json_response({"ok": True}, status=201)


# ================================================================== activity, plan, connections


_AUDIT_TEXT = {
    "entry.confirm": ("entry", lambda d: f"{ENTRY_LABELS.get(d.get('kind'), 'Entry')} of Rs {d.get('total', 0):,.0f} " + ("sent for approval" if d.get("status") == "awaiting_approval" else "saved"), "Tap"),
    "entry.approve": ("entry", lambda d: f"Approved an entry of Rs {d.get('total', 0):,.0f}", "Tap"),
    "entry.reject": ("entry", lambda d: f"Rejected an entry of Rs {d.get('total', 0):,.0f}", "Tap"),
    "entry.undo": ("undo", lambda d: "Undid a saved entry", "Tap"),
    "customer.credit_limit": ("security", lambda d: f"Credit limit for {d.get('customer')} changed to Rs {d.get('limit', 0):,.0f}", "PIN"),
    "pin.set": ("security", lambda d: "PIN set or changed", "PIN"),
    "reminder.create": ("command", lambda d: f"Reminder to {d.get('customer')}: {d.get('status')}", "Tap"),
    "stock.adjust": ("entry", lambda d: f"Stock count of {d.get('product')} corrected by {d.get('change'):+g}", "Tap"),
    "import.commit": ("import", lambda d: f"Imported {d.get('created', 0)} records from {d.get('file', 'a file')}", "Tap"),
    "pos_discovery.grant": ("security", lambda d: "Allowed POS schema discovery", "Tap"),
    "pos_discovery.revoke": ("security", lambda d: "Stopped POS schema discovery", "Tap"),
    "team.invite": ("security", lambda d: f"Invited a {d.get('role')}", "Tap"),
    "team.join": ("security", lambda d: f"A new {d.get('role')} joined", "-"),
    "data.export": ("security", lambda d: "Downloaded an export of all data", "PIN"),
    "data.delete": ("security", lambda d: "Deleted all cloud data", "PIN"),
}


@endpoint(*TENANT_ROLES)
async def activity(request: web.Request) -> web.Response:
    """What happened, by whom. The owner sees everyone; everyone else sees only their own actions."""
    store, user = request.app[STORE], request[USER]
    tenant_id, only_me = user["tenant_id"], user["role"] != "owner"
    names = {u["id"]: u["display_name"] or u["username"] for u in store.tenant_users(tenant_id)}
    items = []
    for a in store._all("SELECT id, actor_id, action, detail, created_at FROM audit_log WHERE tenant_id = ? ORDER BY id DESC LIMIT 150", (tenant_id,)):
        spec = _AUDIT_TEXT.get(a["action"])
        if spec is None or (only_me and a["actor_id"] != user["id"]):
            continue
        kind, text, confirmed = spec
        try:
            detail = json.loads(a["detail"])
        except json.JSONDecodeError:
            detail = {}
        items.append({"id": f"a{a['id']}", "at": a["created_at"], "who": names.get(a["actor_id"], "System"), "kind": kind, "text": text(detail), "confirmed": confirmed, "model": "-"})
    query = "SELECT id, user_id, created_at, query, status, model, channel FROM ai_requests WHERE tenant_id = ? AND status IN ('ok','draft','confirm') AND channel != 'explain'"
    params: list = [tenant_id]
    if only_me:
        query, params = query + " AND user_id = ?", params + [user["id"]]
    for r in request.app[TELEMETRY].store._all(query + " ORDER BY created_at DESC LIMIT 150", tuple(params)):
        text = r["query"]
        items.append({"id": f"r{r['id']}", "at": r["created_at"], "who": names.get(r["user_id"], "-"), "kind": "entry" if r["status"] == "draft" else "question",
                      "text": (f"Recorded: {text}" if r["status"] == "draft" else f"Asked: {text}") if text else ("Recorded an entry" if r["status"] == "draft" else "Asked a question"),
                      "confirmed": "-", "model": r["model"] or "-"})
    items.sort(key=lambda i: i["at"], reverse=True)
    return web.json_response({"items": items[:100]})


@endpoint(*roles_for("plan.view"))
async def get_plan(request: web.Request) -> web.Response:
    store, tenant, user = request.app[STORE], _tenant(request), request[USER]
    price = plan_price(tenant["plan"])
    today = datetime.now()
    month_start = datetime(today.year, today.month, 1).timestamp()
    renews = f"1 {MONTHS[today.month % 12]}"
    return web.json_response({"name": tenant["plan"].title(), "price": f"Rs {price:,.0f} a month" if price else "Free during the pilot", "quota": tenant["monthly_query_quota"],
                              "used": store.queries_this_month(tenant["id"]), "renews": renews, "invoices": [],
                              "ai_usage": request.app[TELEMETRY].usage_for_plan(tenant["id"], user["id"], month_start)})


@endpoint(*roles_for("connections.view"))
async def connections(request: web.Request) -> web.Response:
    status = await request.app[MESSAGING].status()
    settings = request.app[SHOP].settings(request[USER]["tenant_id"])
    return web.json_response({"whatsapp": {"linked": status.linked, "number": status.number, "templates": [{"name": t["name"], "status": t["status"]} for t in status.templates]},
                              "voice": {"replyWithVoice": settings["replyWithVoice"], "language": settings["voiceLanguage"]}})


# ================================================================== export and delete


@endpoint(*OWNER)
async def export_data(request: web.Request) -> web.Response:
    """Everything the cloud holds for this shop, as one JSON file. Credentials, PIN hashes and tokens are never included."""
    store, shop, memory, user = request.app[STORE], request.app[SHOP], request.app[ASSISTANT].memory, request[USER]
    tenant_id = user["tenant_id"]
    people = store.tenant_users(tenant_id)
    package = {
        "exported_at": time.time(), "shop": {"tenant": {k: _tenant(request)[k] for k in ("name", "plan")}, "users": [{k: u[k] for k in ("username", "display_name", "phone", "role")} for u in people]},
        **shop.export(tenant_id),
        "memories": [{k: m[k] for k in ("layer", "key", "content", "status", "source", "created_at")} for u in people for m in memory.items(u["id"], statuses=("active", "pending"))],
        "conversations": [{"title": t["title"], "language": t["language"], "created_at": t["created_at"]} for u in people for t in memory.threads(u["id"], 200)],
        "activity": [{"action": a["action"], "detail": json.loads(a["detail"]), "at": a["created_at"]} for a in store._all("SELECT action, detail, created_at FROM audit_log WHERE tenant_id = ? ORDER BY id", (tenant_id,))],
    }
    _audit(request, "data.export", {})
    return web.Response(text=json.dumps(package, ensure_ascii=False, indent=2), content_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="munshi-export.json"', "Cache-Control": "no-store"})


@endpoint(*OWNER)
async def delete_data(request: web.Request) -> web.Response:
    """Erase the cloud's copy of this shop's data. The shop computer's own records are untouched, and so are the users, the
    tenant and the audit trail (which is append-only by design and holds no message content)."""
    body, store, shop, memory, user = await _json_body(request), request.app[STORE], request.app[SHOP], request.app[ASSISTANT].memory, request[USER]
    _require_pin(request, body.get("pin"))
    tenant_id = user["tenant_id"]
    shop.delete_tenant_data(tenant_id)
    for u in store.tenant_users(tenant_id):
        memory.forget_user(u["id"])
    with request.app[TELEMETRY].store._tx() as c:         # the AI usage rows live in the Logs database in production
        c.execute("UPDATE ai_requests SET query = NULL, transcript = NULL, output = NULL, interpretation = NULL, memory_used = NULL WHERE tenant_id = ?", (tenant_id,))
    with (store.logs or store)._tx() as c:
        c.execute("UPDATE query_log SET question = '[deleted]', spec = NULL WHERE tenant_id = ?", (tenant_id,))
    _audit(request, "data.delete", {})
    return web.json_response({"ok": True})


def add_account_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/team", list_team)
    r.add_post("/api/team/invite", invite)
    r.add_post("/api/team/join", join)
    r.add_get("/api/activity", activity)
    r.add_get("/api/plan", get_plan)
    r.add_get("/api/connections", connections)
    r.add_post("/api/data/export", export_data)
    r.add_post("/api/data/delete", delete_data)

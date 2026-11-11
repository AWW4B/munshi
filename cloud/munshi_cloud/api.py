"""HTTP API for the phone app, the Systoso admin dashboard and agent enrollment."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict, deque
from functools import wraps

from aiohttp import web
from munshi_protocol import SpecError, validate_spec

from . import answers, catalogue
from .gateway import AgentError, AgentHub, AgentUnavailable
from .planner import Planner, PlannerUnavailable
from .security import DUMMY_PASSWORD_HASH, MAX_USERNAME_LENGTH, MIN_PASSWORD_LENGTH, hash_password, verify_password
from .store import Store

STORE = web.AppKey("store", Store)
HUB = web.AppKey("hub", AgentHub)
PLANNER = web.AppKey("planner", Planner)
LIMITER = web.AppKey("limiter", object)
USER = web.RequestKey("user", dict)
TOKEN = web.RequestKey("token", str)

TENANT_ROLES = ("owner", "accountant", "viewer")  # display order: the first is the default for new users
MAX_QUESTION_CHARS = 500
CONTEXT_WINDOW_S = 30 * 60


class RateLimiter:
    """In-process sliding-window limiter. Per-instance only; use a shared store when running several instances."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str, limit: int, window_s: float) -> bool:
        now, hits = time.monotonic(), self._hits[key]
        while hits and hits[0] <= now - window_s:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        if len(self._hits) > 10_000:  # drop idle keys so the table cannot grow without bound
            for idle in [k for k, v in self._hits.items() if not v or v[-1] <= now - window_s]:
                del self._hits[idle]
        return True


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


async def _json_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "Body must be a JSON object."}), content_type="application/json")
    return body


def requires(*roles: str):
    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: web.Request):
            header = request.headers.get("Authorization", "")
            token = header[7:] if header.startswith("Bearer ") else ""
            user = request.app[STORE].session_user(token) if token else None
            if user is None:
                return _error(401, "Please log in.")
            if user["role"] not in roles:
                return _error(403, "Not allowed.")
            request[USER], request[TOKEN] = user, token
            return await handler(request)

        return wrapper

    return decorator


# Authentication


async def login(request: web.Request) -> web.Response:
    store = request.app[STORE]
    if not request.app[LIMITER].allow(f"login:{request.remote}", 10, 60):
        return _error(429, "Too many attempts. Wait a minute.")
    body = await _json_body(request)
    username, password = str(body.get("username", ""))[:MAX_USERNAME_LENGTH], str(body.get("password", ""))[:256]
    user = store.user_by_username(username)
    # scrypt is deliberately slow; keep it off the event loop. Unknown users pay the same cost.
    valid = await asyncio.to_thread(verify_password, password, user["password_hash"] if user else DUMMY_PASSWORD_HASH)
    if user is None:
        return _error(401, "Wrong username or password.")
    if user["locked_until"] > time.time():
        return _error(423, "Account locked after failed attempts. Try again in 15 minutes.")
    if not valid or not user["active"]:
        store.record_login_failure(user["id"])
        return _error(401, "Wrong username or password.")
    if user["tenant_id"] and store.get_tenant(user["tenant_id"])["status"] != "active":
        return _error(403, "This account is suspended. Please contact support.")
    token = store.create_session(user["id"])
    store.audit("login", {"username": user["username"]}, actor_id=user["id"], tenant_id=user["tenant_id"])
    return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})


@requires("staff", *TENANT_ROLES)
async def logout(request: web.Request) -> web.Response:
    request.app[STORE].revoke_session(request[TOKEN])
    return web.json_response({"ok": True})


@requires("staff", *TENANT_ROLES)
async def me(request: web.Request) -> web.Response:
    user, store, hub = request[USER], request.app[STORE], request.app[HUB]
    shops = []
    if user["tenant_id"]:
        shops = [{"id": s["id"], "name": s["name"], "online": hub.is_connected(s["id"])} for s in store.shops_for_tenant(user["tenant_id"])]
    return web.json_response({"username": user["username"], "role": user["role"], "shops": shops, "examples": list(catalogue.EXAMPLES)})


# Owner questions


@requires(*TENANT_ROLES)
async def ask(request: web.Request) -> web.Response:
    user, store = request[USER], request.app[STORE]
    if not request.app[LIMITER].allow(f"ask:{user['id']}", 30, 60):
        return _error(429, "Too many questions. Wait a minute.")
    body = await _json_body(request)
    question = str(body.get("question", "")).strip()
    if not 1 <= len(question) <= MAX_QUESTION_CHARS:
        return _error(400, f"Ask a question of 1 to {MAX_QUESTION_CHARS} characters.")

    shop_id = body.get("shop_id")
    shop = next((s for s in store.shops_for_tenant(user["tenant_id"]) if not shop_id or s["id"] == shop_id), None)
    if shop is None:
        return _error(404, "Shop not found.")
    tenant = store.get_tenant(user["tenant_id"])
    if store.queries_this_month(tenant["id"]) >= tenant["monthly_query_quota"]:
        return _error(402, "Monthly question limit reached for your plan.")

    planner = request.app[PLANNER]
    matched = catalogue.match(question)
    route, model = ("catalogue", None) if matched else ("llm", planner.model)
    entry = {"tenant_id": tenant["id"], "shop_id": shop["id"], "user_id": user["id"], "question": question, "route": route, "model": model}

    def record(status: str, **extra) -> None:
        store.log_query(**entry, status=status, **extra)

    def reply(answer: str) -> web.Response:
        return web.json_response({"kind": "message", "answer": answer})

    try:
        if matched:
            spec = catalogue.build(*matched)
        else:
            if not planner.enabled:
                record("unsupported", error="planner disabled")
                return reply(HELP_TEXT)
            try:
                plan = await planner.plan(question, _recent_context(store, user["id"]))
            except PlannerUnavailable as exc:
                record("error", error=str(exc)[:500])
                return _error(503, "The assistant is busy. Please try again shortly.")
            if plan.action in {"clarify", "unsupported"}:
                record(plan.action)
                return reply(plan.message or HELP_TEXT)
            spec = catalogue.build(plan.catalogue_id, plan.params or {}) if plan.action == "catalogue" else plan.spec
        spec = validate_spec(spec)
    except SpecError as exc:
        record("rejected", error=str(exc)[:500])
        return reply(f"I couldn't turn that into a safe lookup ({exc}) Try asking another way.")

    output_types = spec.pop("output_types")
    try:
        result = await request.app[HUB].query(shop["id"], spec)
    except AgentUnavailable:
        record("offline", spec=spec)
        return _error(503, "Your shop computer is offline. Make sure it is on and connected to the internet.")
    except AgentError as exc:
        record("error", spec=spec, error=f"{exc.code}: {exc}"[:500])
        return _error(502, str(exc))

    rows = answers.normalise_rows(result["rows"], output_types)
    record("ok", spec=spec, row_count=len(rows), elapsed_ms=result.get("elapsed_ms"))
    return web.json_response(
        {
            "kind": "result",
            "answer": answers.summarise(result["columns"], output_types, rows, result["truncated"]),
            "columns": result["columns"],
            "column_types": output_types,
            "rows": rows,
            "truncated": result["truncated"],
            "route": route,
        }
    )


HELP_TEXT = "Try asking: " + ", ".join(f"'{e}'" for e in catalogue.EXAMPLES) + "."


def _recent_context(store: Store, user_id: str) -> list[tuple[str, dict]]:
    cutoff = time.time() - CONTEXT_WINDOW_S
    rows = [r for r in store.query_history(user_id, 3) if r["status"] == "ok" and r["spec"] and r["created_at"] >= cutoff]
    return [(r["question"], json.loads(r["spec"])) for r in reversed(rows)]


@requires(*TENANT_ROLES)
async def history(request: web.Request) -> web.Response:
    rows = request.app[STORE].query_history(request[USER]["id"], 30)
    return web.json_response([{k: r[k] for k in ("question", "status", "row_count", "created_at")} for r in rows])


# Systoso administration


@requires("staff")
async def list_tenants(request: web.Request) -> web.Response:
    return web.json_response({"tenants": request.app[STORE].list_tenants(), "roles": list(TENANT_ROLES), "min_password_length": MIN_PASSWORD_LENGTH})


@requires("staff")
async def create_tenant(request: web.Request) -> web.Response:
    body = await _json_body(request)
    name = str(body.get("name", "")).strip()
    quota = body.get("monthly_query_quota", 1000)
    if not 2 <= len(name) <= 120 or not isinstance(quota, int) or quota < 0:
        return _error(400, "A tenant needs a name (2-120 characters) and a non-negative integer quota.")
    tenant = request.app[STORE].create_tenant(name, str(body.get("plan", "pilot"))[:32], quota)
    request.app[STORE].audit("tenant.create", {"tenant_id": tenant["id"], "name": name}, actor_id=request[USER]["id"])
    return web.json_response(tenant, status=201)


@requires("staff")
async def set_tenant_status(request: web.Request) -> web.Response:
    body = await _json_body(request)
    status, tenant_id = body.get("status"), request.match_info["tenant_id"]
    if status not in {"active", "suspended"} or request.app[STORE].get_tenant(tenant_id) is None:
        return _error(400, "Status must be active or suspended for an existing tenant.")
    request.app[STORE].set_tenant_status(tenant_id, status)
    request.app[STORE].audit("tenant.status", {"status": status}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    if status == "suspended":
        for agent_id in request.app[STORE].agent_ids_for_tenant(tenant_id):
            await request.app[HUB].disconnect(agent_id)
    return web.json_response({"ok": True})


@requires("staff")
async def create_shop(request: web.Request) -> web.Response:
    body, tenant_id = await _json_body(request), request.match_info["tenant_id"]
    name = str(body.get("name", "")).strip()
    if request.app[STORE].get_tenant(tenant_id) is None or not 2 <= len(name) <= 120:
        return _error(400, "Unknown tenant or invalid shop name.")
    shop = request.app[STORE].create_shop(tenant_id, name)
    request.app[STORE].audit("shop.create", {"shop_id": shop["id"], "name": name}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    return web.json_response(shop, status=201)


@requires("staff")
async def create_user(request: web.Request) -> web.Response:
    body, tenant_id, store = await _json_body(request), request.match_info["tenant_id"], request.app[STORE]
    username, password, role = str(body.get("username", "")).strip(), str(body.get("password", "")), body.get("role", "owner")
    if store.get_tenant(tenant_id) is None or role not in TENANT_ROLES:
        return _error(400, "Unknown tenant or role.")
    if not 3 <= len(username) <= MAX_USERNAME_LENGTH or len(password) < MIN_PASSWORD_LENGTH:
        return _error(400, f"Username must be 3-{MAX_USERNAME_LENGTH} characters and the password at least {MIN_PASSWORD_LENGTH}.")
    if store.user_by_username(username):
        return _error(409, "That username is taken.")
    user = store.create_user(tenant_id, username, await asyncio.to_thread(hash_password, password), role)
    store.audit("user.create", {"user_id": user["id"], "username": username, "role": role}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    return web.json_response({k: user[k] for k in ("id", "username", "role")}, status=201)


@requires("staff")
async def set_user_active(request: web.Request) -> web.Response:
    body, user_id, store = await _json_body(request), request.match_info["user_id"], request.app[STORE]
    target = store.get_user(user_id)
    if target is None or target["role"] == "staff" or not isinstance(body.get("active"), bool):
        return _error(400, "Unknown user or invalid value.")
    store.set_user_active(user_id, body["active"])
    store.audit("user.active", {"user_id": user_id, "active": body["active"]}, actor_id=request[USER]["id"], tenant_id=target["tenant_id"])
    return web.json_response({"ok": True})


@requires("staff")
async def enrollment_code(request: web.Request) -> web.Response:
    store, shop_id = request.app[STORE], request.match_info["shop_id"]
    shop = store.get_shop(shop_id)
    if shop is None:
        return _error(404, "Shop not found.")
    code = store.create_enrollment_code(shop_id)
    store.audit("agent.enrollment_code", {"shop_id": shop_id}, actor_id=request[USER]["id"], tenant_id=shop["tenant_id"])
    return web.json_response({"code": code, "expires_in_hours": 24})


@requires("staff")
async def list_agents(request: web.Request) -> web.Response:
    live = request.app[HUB].connected_agent_ids()
    agents = request.app[STORE].list_agents()
    for agent in agents:
        agent["connected"] = agent["id"] in live
    return web.json_response(agents)


@requires("staff")
async def revoke_agent(request: web.Request) -> web.Response:
    store, agent_id = request.app[STORE], request.match_info["agent_id"]
    if store.get_agent(agent_id) is None:
        return _error(404, "Agent not found.")
    store.set_agent_status(agent_id, "revoked")
    await request.app[HUB].disconnect(agent_id)
    store.audit("agent.revoke", {"agent_id": agent_id}, actor_id=request[USER]["id"])
    return web.json_response({"ok": True})


@requires("staff")
async def rotate_agent_token(request: web.Request) -> web.Response:
    agent_id = request.match_info["agent_id"]
    try:
        rotated = await request.app[HUB].rotate_token(agent_id)
    except (AgentError, AgentUnavailable):
        return _error(504, "The agent did not confirm the new token; the old one stays valid. Try again.")
    if not rotated:
        return _error(409, "Agent is not connected; rotate when it is online.")
    request.app[STORE].audit("agent.rotate_token", {"agent_id": agent_id}, actor_id=request[USER]["id"])
    return web.json_response({"ok": True})


@requires("staff")
async def usage(request: web.Request) -> web.Response:
    return web.json_response(request.app[STORE].usage_report())


@requires("staff")
async def audit_log(request: web.Request) -> web.Response:
    return web.json_response(request.app[STORE].audit_entries(200))


# Agent enrollment


async def enroll_agent(request: web.Request) -> web.Response:
    if not request.app[LIMITER].allow(f"enroll:{request.remote}", 5, 300):
        return _error(429, "Too many attempts.")
    body = await _json_body(request)
    store = request.app[STORE]
    enrolled = store.enroll_agent(str(body.get("code", ""))[:32], str(body.get("agent_version", ""))[:20])
    if enrolled is None:
        return _error(401, "Invalid or expired enrollment code.")
    agent, token = enrolled
    shop = store.get_shop(agent["shop_id"])
    store.audit("agent.enroll", {"agent_id": agent["id"], "shop_id": shop["id"], "remote": request.remote}, tenant_id=shop["tenant_id"])
    return web.json_response({"agent_id": agent["id"], "token": token, "shop_name": shop["name"]})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok", "agents_connected": len(request.app[HUB].connected_agent_ids())})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/api/auth/login", login)
    app.router.add_post("/api/auth/logout", logout)
    app.router.add_get("/api/me", me)
    app.router.add_post("/api/ask", ask)
    app.router.add_get("/api/history", history)
    app.router.add_get("/api/admin/tenants", list_tenants)
    app.router.add_post("/api/admin/tenants", create_tenant)
    app.router.add_post("/api/admin/tenants/{tenant_id}/status", set_tenant_status)
    app.router.add_post("/api/admin/tenants/{tenant_id}/shops", create_shop)
    app.router.add_post("/api/admin/tenants/{tenant_id}/users", create_user)
    app.router.add_post("/api/admin/users/{user_id}/active", set_user_active)
    app.router.add_post("/api/admin/shops/{shop_id}/enrollment-code", enrollment_code)
    app.router.add_get("/api/admin/agents", list_agents)
    app.router.add_post("/api/admin/agents/{agent_id}/revoke", revoke_agent)
    app.router.add_post("/api/admin/agents/{agent_id}/rotate", rotate_agent_token)
    app.router.add_get("/api/admin/usage", usage)
    app.router.add_get("/api/admin/audit", audit_log)
    app.router.add_post("/api/agent/enroll", enroll_agent)
    app.router.add_get("/healthz", health)

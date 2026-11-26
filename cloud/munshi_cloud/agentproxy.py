"""The cloud's side of the POS agent: its AI proxy and its activity log. Replaces the zip's main_server.py.

The POS agent runs inside the shop server on the shop's computer and holds no API key. When it needs the model -- to
write SQL for a question, to phrase an answer, or for the assistant's own reasoning -- it calls this server:

    POST /api/agent/chat     one model call, made here with the server's key (from /etc/munshi/munshi.env only)
    POST /api/agent/speak, /api/agent/transcribe    the shop computer's voice: see agentspeech.py
    POST /api/agent/logs     what the agent did (connected a database, built its index, hit an error)
    POST /api/shop/agent-code   an owner asks for a one-time code to link their shop computer (enrollment)

What the zip's main_server.py did not do, and this does:
  * Both agent routes require the shop's enrolled agent token (`X-Munshi-Agent: <agent id>` and
    `Authorization: Bearer <token>`), issued by /api/agent/enroll from a one-time code. A revoked agent, a suspended
    shop or a tenant whose AI is switched off gets nothing.
  * Every call counts against the tenant's monthly AI allowance, with a per-agent rate limit.
  * The client cannot choose the model or raise the token limit; the server's configuration decides both.

What must never happen to the content -- the question, the schema, and up to 50 result rows of the shop's own data
that the agent may send so the model can phrase an answer -- and how that is kept:
  * The model is called without a trace, so the observability recorder, which stores prompts and responses, never
    sees this call.
  * The usage row written to the Logs database carries numbers only: tokens, cost, timing, model, status. Its
    question and answer columns are left empty, and nothing here logs a request or response body.
  * Nothing is cached. The content exists in this process for the length of one request.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid

from aiohttp import web

from . import entitlements
from .api import LIMITER, LOGS, STORE, USER, _error, _json_body, requires
from .llm import LLMClient, LLMNotConfigured, LLMRejected, LLMUnavailable

log = logging.getLogger("munshi.agentproxy")

AGENT_LLM = web.AppKey("agent_llm", LLMClient)

MAX_MESSAGES = 40
MAX_CHARS = 60_000                     # every message's content together: a schema plus 50 rows fits with room
MAX_SCHEMA_BYTES = 8_000
MAX_TOKENS = 1_500
CALLS_PER_MINUTE = 60
_SCHEMA_NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL NOT NULL, agent_id TEXT NOT NULL, tenant_id TEXT NOT NULL, shop_id TEXT NOT NULL,
    severity TEXT NOT NULL, event TEXT, message TEXT, version TEXT);
CREATE INDEX IF NOT EXISTS agent_events_agent_time ON agent_events(agent_id, created_at);
CREATE INDEX IF NOT EXISTS agent_events_tenant_time ON agent_events(tenant_id, created_at);
"""


def _month_start() -> float:
    now = time.gmtime()
    return time.mktime((now.tm_year, now.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def _usage_store(app: web.Application):
    return app.get(LOGS) or app[STORE]


# ---------------------------------------------------------------------------- who is calling
async def _authenticate(request: web.Request) -> dict | web.Response:
    agent_id = request.headers.get("X-Munshi-Agent", "").strip()
    header = request.headers.get("Authorization", "")
    token = header[7:].strip() if header.startswith("Bearer ") else ""
    if not agent_id or not token:
        return _error(401, "This needs the shop computer's link to Munshi. Link it again from the desktop app.")
    agent = request.app[STORE].authenticate_agent(agent_id[:64], token[:200])
    if agent is None:
        return _error(401, "This shop computer's link is not valid any more. Link it again from the desktop app.")
    if agent.get("status") != "active":
        return _error(403, "This shop computer's link has been revoked.")
    if agent.get("tenant_status") != "active":
        return _error(403, "This shop's Munshi account is suspended.")
    return agent


# ---------------------------------------------------------------------------- the proxy
def _clean_messages(body: dict) -> tuple[list[dict], str]:
    """Messages as the model client wants them: leading system messages become the system prompt."""
    raw = body.get("messages")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_MESSAGES:
        raise ValueError(f"Send 1 to {MAX_MESSAGES} messages.")
    system_parts, messages, total = [], [], 0
    extra_system = body.get("system")
    if isinstance(extra_system, str) and extra_system:
        system_parts.append(extra_system)
    for m in raw:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("Each message needs a role (system, user or assistant) and text content.")
        total += len(m["content"])
        if m["role"] == "system" and not messages:
            system_parts.append(m["content"])
        else:
            messages.append({"role": "user" if m["role"] == "system" else m["role"], "content": m["content"]})
    total += sum(len(s) for s in system_parts)
    if total > MAX_CHARS:
        raise ValueError(f"The request is too long ({total} characters; the limit is {MAX_CHARS}).")
    if not messages:
        raise ValueError("Send at least one user message.")
    return messages, "\n\n".join(system_parts)


def agent_calls_this_month(app: web.Application, tenant_id: str) -> int:
    row = _usage_store(app)._one(
        "SELECT COUNT(*) AS n FROM ai_requests WHERE tenant_id = ? AND channel = 'agent' AND status = 'ok' AND created_at >= ?",
        (tenant_id, _month_start()))
    return int((row or {}).get("n") or 0)


def _record(app: web.Application, agent: dict, *, status: str, result=None, error: str | None = None, started: float) -> None:
    """One usage row and one call row: numbers only. The question and answer columns stay empty, by design."""
    request_id = "agt_" + uuid.uuid4().hex[:20]
    now = time.time()
    tokens_in = getattr(result, "input_tokens", 0) or 0
    tokens_out = getattr(result, "output_tokens", 0) or 0
    cost = round(getattr(result, "cost_usd", 0.0) or 0.0, 6)
    provider, model = getattr(result, "provider", None), getattr(result, "model", None)
    total_ms = int((time.monotonic() - started) * 1000)
    store = _usage_store(app)
    try:
        with store._tx() as c:
            c.execute("INSERT INTO ai_requests (id, created_at, tenant_id, user_id, channel, status, error, provider, model, "
                      "input_tokens, output_tokens, total_ms, cost_usd, route) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (request_id, now, agent["tenant_id"], None, "agent", status, (error or None) and error[:200], provider, model,
                       tokens_in, tokens_out, total_ms, cost, "agent_chat"))
            c.execute("INSERT INTO ai_calls (request_id, created_at, component, provider, model, status, input_tokens, output_tokens, "
                      "total_ms, retries, cost_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (request_id, now, "agent", provider, model, status, tokens_in, tokens_out, total_ms,
                       getattr(result, "retries", 0) or 0, cost))
    except Exception:  # noqa: BLE001 - usage accounting must never break an answer
        log.warning("could not record an agent call's usage", exc_info=True)


async def chat(request: web.Request) -> web.Response:
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    app, store = request.app, request.app[STORE]
    if not await app[LIMITER].allow(f"agent-chat:{agent['id']}", CALLS_PER_MINUTE, 60):
        return _error(429, "Too many questions at once. Wait a minute.")
    resolved = entitlements.resolve(store, agent["tenant_id"], agent["shop_id"])
    if not resolved["features"].get("ask"):          # AI is off until an admin approves the shop (accessapi.py)
        return entitlements.deny_response("ask", resolved["reasons"])
    tenant = store.get_tenant(agent["tenant_id"]) or {}
    allowance = int(tenant.get("monthly_query_quota") or 0)
    used = agent_calls_this_month(app, agent["tenant_id"]) + store.queries_this_month(agent["tenant_id"])
    if used >= allowance:
        return _error(402, "This month's AI allowance for your plan is used up. It renews on the 1st.")
    try:
        body = await _json_body(request)
        messages, system = _clean_messages(body)
        schema = body.get("json_schema")
        if schema is not None and (not isinstance(schema, dict) or len(json.dumps(schema)) > MAX_SCHEMA_BYTES):
            raise ValueError("json_schema must be a small JSON object.")
        if body.get("json_mode") and schema is None:
            raise ValueError("JSON replies need a json_schema: the model is asked for that exact shape.")
        schema_name = str(body.get("schema_name") or "reply")
        if not _SCHEMA_NAME.match(schema_name):
            raise ValueError("schema_name may use letters, digits, - and _ only.")
        temperature = body.get("temperature", 0)
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 1:
            raise ValueError("temperature must be between 0 and 1.")
        max_tokens = body.get("max_tokens") or MAX_TOKENS
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= MAX_TOKENS:
            raise ValueError(f"max_tokens must be between 1 and {MAX_TOKENS}.")
    except ValueError as exc:
        return _error(400, str(exc))
    started = time.monotonic()
    try:
        # No trace: a traced call is stored, prompt and response, by the observability recorder. This one never is.
        result = await app[AGENT_LLM].complete(messages, system=system, json_schema=schema, schema_name=schema_name,
                                               max_tokens=max_tokens, temperature=float(temperature))
    except LLMNotConfigured:
        _record(app, agent, status="error", error="not_configured", started=started)
        return _error(503, "AI is not configured on the Munshi server yet.")
    except LLMUnavailable:
        _record(app, agent, status="error", error="unavailable", started=started)
        return _error(503, "The AI service is busy. Try again in a moment.")
    except LLMRejected:
        _record(app, agent, status="error", error="rejected", started=started)
        return _error(502, "The AI service could not answer that request.")
    _record(app, agent, status="ok", result=result, started=started)
    return web.json_response({"content": result.text, "model": result.model,
                              "usage": {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens},
                              "allowance": {"used": used + 1, "limit": allowance}})


# ---------------------------------------------------------------------------- activity
LEVELS = ("debug", "info", "warning", "error")


async def logs(request: web.Request) -> web.Response:
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not await request.app[LIMITER].allow(f"agent-logs:{agent['id']}", 120, 60):
        return _error(429, "Too many log lines. Wait a minute.")
    body = await _json_body(request)
    level = str(body.get("level") or "info").lower()
    if level not in LEVELS:
        level = "info"
    event = str(body.get("event") or "")[:60] or None
    message = str(body.get("message") or "")[:500]
    version = request.headers.get("X-Munshi-Agent-Version", "")[:20]
    store = _usage_store(request.app)
    with store._tx() as c:
        c.execute("INSERT INTO agent_events (created_at, agent_id, tenant_id, shop_id, severity, event, message, version) "
                  "VALUES (?,?,?,?,?,?,?,?)", (time.time(), agent["id"], agent["tenant_id"], agent["shop_id"], level, event, message, version))
    request.app[STORE].touch_agent(agent["id"], version or agent.get("version") or "")
    return web.json_response({"status": "ok"})


# ---------------------------------------------------------------------------- requests reported by the shop computer
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TEXT_FIELDS = {"query": 8_000, "output": 8_000, "transcript": 4_000, "interpretation": 4_000, "confirmation_reason": 500, "error": 500, "language": 12, "route": 40,
                "status": 24, "model": 80, "provider": 40, "feedback": 40, "user_label": 80, "prompt_version": 40}
_COUNTS = ("input_tokens", "output_tokens", "cached_tokens", "retries", "needed_confirmation", "user_corrected")      # whole numbers, 0 when absent
_TIMES = ("ttft_ms", "total_ms", "stt_ms", "tts_ms")                                                                  # milliseconds, empty when not measured
CHANNELS = {"text", "voice", "form", "explain", "chat", "api"}


def _num(value, cast=int, high=10**12):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return cast(min(max(value, 0), high))


def request_row(body: dict, agent: dict, now: float) -> tuple[dict, list[dict]]:
    """A request record from a shop computer, made safe to store: bounded text, whole numbers, and the tenant and shop of the agent that
    sent it, never what the body says. Raises ValueError for something that is not a record."""
    from .logsafe import scrub_secrets

    raw = body.get("request") if isinstance(body.get("request"), dict) else body
    request_id = str(raw.get("id") or "")
    if not _REQUEST_ID.match(request_id):
        raise ValueError("A request needs an id of letters, digits, - and _.")
    created = raw.get("created_at")
    created = float(created) if isinstance(created, (int, float)) and not isinstance(created, bool) and now - 7 * 86400 < created < now + 120 else now
    row = {"id": request_id, "created_at": created, "tenant_id": agent["tenant_id"], "shop_id": agent["shop_id"],
           "user_id": str(raw.get("user_id") or "")[:64] or None}
    for name, limit in _TEXT_FIELDS.items():
        value = raw.get(name)
        row[name] = scrub_secrets(str(value))[:limit] if value not in (None, "") else None
    row["channel"] = raw.get("channel") if raw.get("channel") in CHANNELS else "text"          # "agent" is the proxy's own rows: a shop cannot claim it
    row["status"] = row["status"] or "ok"
    for name in _COUNTS:
        row[name] = _num(raw.get(name)) or 0
    for name in _TIMES:
        row[name] = _num(raw.get(name))
    row["needed_confirmation"], row["user_corrected"] = int(bool(row["needed_confirmation"])), int(bool(row["user_corrected"]))
    row["cost_usd"] = round(_num(raw.get("cost_usd"), float, 1000.0) or 0.0, 6)
    calls = []
    for call in (body.get("calls") or [])[:30]:
        if isinstance(call, dict):
            calls.append({"component": str(call.get("component") or "model")[:40], "provider": str(call.get("provider") or "")[:40] or None, "model": str(call.get("model") or "")[:80] or None,
                          "status": str(call.get("status") or "ok")[:24], "input_tokens": _num(call.get("input_tokens")) or 0, "output_tokens": _num(call.get("output_tokens")) or 0,
                          "ttft_ms": _num(call.get("ttft_ms")), "total_ms": _num(call.get("total_ms")), "retries": _num(call.get("retries")) or 0,
                          "cost_usd": round(_num(call.get("cost_usd"), float, 1000.0) or 0.0, 6), "error": (scrub_secrets(str(call["error"]))[:300] if call.get("error") else None)})
    return row, calls


async def requests_report(request: web.Request) -> web.Response:
    """POST /api/agent/requests: a shop computer reports one finished assistant request (and again when feedback arrives; the row is replaced).
    Stored in the Logs database where staff read it. The proxy's own per-call rows (channel 'agent') stay for the monthly allowance."""
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not await request.app[LIMITER].allow(f"agent-requests:{agent['id']}", 600, 60):
        return _error(429, "Too many reports. Wait a minute.")
    try:
        row, calls = request_row(await _json_body(request), agent, time.time())
    except ValueError as exc:
        return _error(400, str(exc))
    store = _usage_store(request.app)
    owner = store._one("SELECT tenant_id FROM ai_requests WHERE id = ?", (row["id"],))
    if owner and owner["tenant_id"] != agent["tenant_id"]:
        return _error(409, "That request id belongs to another shop.")
    columns = list(row)
    with store._tx() as c:         # replaced as a whole: the same report sent twice, or sent again with feedback, leaves one row
        c.execute("DELETE FROM ai_calls WHERE request_id = ?", (row["id"],))
        c.execute("DELETE FROM ai_requests WHERE id = ?", (row["id"],))
        c.execute(f"INSERT INTO ai_requests ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", [row[k] for k in columns])
        for call in calls:
            c.execute("INSERT INTO ai_calls (request_id, created_at, component, provider, model, status, input_tokens, output_tokens, ttft_ms, total_ms, retries, cost_usd, error) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (row["id"], row["created_at"], call["component"], call["provider"], call["model"], call["status"], call["input_tokens"],
                                                           call["output_tokens"], call["ttft_ms"], call["total_ms"], call["retries"], call["cost_usd"], call["error"]))
    return web.json_response({"status": "ok"})


# ---------------------------------------------------------------------------- linking a shop computer
@requires("owner")
async def agent_code(request: web.Request) -> web.Response:
    """An owner links their own shop computer: a one-time code the desktop app trades for the agent's token."""
    user, store = request[USER], request.app[STORE]
    if not await request.app[LIMITER].allow(f"agent-code:{user['id']}", 10, 3600):
        return _error(429, "Too many codes asked for. Wait a while.")
    body = await _json_body(request)
    shops = store.shops_for_tenant(user["tenant_id"])
    wanted = body.get("shop_id")
    shop = next((s for s in shops if s["id"] == wanted), None) if wanted else (shops[0] if len(shops) == 1 else None)
    if shop is None:
        return _error(404, "Choose which shop this computer belongs to.")
    code = store.create_enrollment_code(shop["id"])
    store.audit("agent.enrollment_code", {"shop_id": shop["id"], "by": "owner"}, actor_id=user["id"], tenant_id=user["tenant_id"])
    return web.json_response({"code": code, "shop_id": shop["id"], "expires_in_hours": 24})


# ---------------------------------------------------------------------------- a team member added from a shop computer
async def team_member(request: web.Request) -> web.Response:
    """A shop computer redeemed an invitation: create that person on the server (it holds every password) in the agent's own shop."""
    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not await request.app[LIMITER].allow(f"agent-team:{agent['id']}", 20, 3600):
        return _error(429, "Too many team members added. Wait a while.")
    from .account import ROLE_IDS
    from .security import MAX_USERNAME_LENGTH, MIN_PASSWORD_LENGTH, hash_password

    body, store = await _json_body(request), request.app[STORE]
    username, password, role = str(body.get("username", "")).strip(), str(body.get("password", "")), str(body.get("role", ""))
    if not 3 <= len(username) <= MAX_USERNAME_LENGTH or len(password) < MIN_PASSWORD_LENGTH:
        return _error(400, f"Username must be 3-{MAX_USERNAME_LENGTH} characters and the password at least {MIN_PASSWORD_LENGTH}.")
    if role not in ROLE_IDS.values():
        return _error(400, "That role cannot be given to a team member.")
    if store.user_by_username(username):
        return _error(409, "That username is taken.")
    created = store.create_user(agent["tenant_id"], username, await asyncio.to_thread(hash_password, password), role)
    store.set_user_profile(created["id"], str(body.get("phone") or "") or None, str(body.get("name", "")).strip()[:80] or None)
    store.audit("team.join", {"user_id": created["id"], "role": role, "via": "shop-computer"}, actor_id=created["id"], tenant_id=agent["tenant_id"])
    return web.json_response({"user_id": created["id"], "username": username, "role": role}, status=201)


def add_agent_proxy_routes(app: web.Application) -> None:
    _usage_store(app).extend(SCHEMA)
    r = app.router
    from .api import enroll_agent

    r.add_post("/api/agent/enroll", enroll_agent)
    r.add_post("/api/agent/chat", chat)
    r.add_post("/api/agent/logs", logs)
    r.add_post("/api/agent/requests", requests_report)
    r.add_post("/api/agent/team/member", team_member)
    r.add_post("/api/shop/agent-code", agent_code)

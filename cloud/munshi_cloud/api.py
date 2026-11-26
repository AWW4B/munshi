"""HTTP API for the phone app, the Systoso admin dashboard and agent enrollment."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections import defaultdict, deque
from functools import wraps

from aiohttp import web
from .agent_actions import clean_screen
from .permissions import capabilities
from .aiconfig import AIConfig
from .assistant import Assistant
from .entitlements import requires_feature
from .posport import PosPort
from .shopdata import ShopData
from .speech import SpeechService
from .telemetry import Telemetry
from .security import DUMMY_PASSWORD_HASH, MAX_USERNAME_LENGTH, MIN_PASSWORD_LENGTH, hash_password, verify_password
from .store import Store

STORE = web.AppKey("store", Store)
LOGS = web.AppKey("logs", object)          # the separate Logs database behind its queue, or None in development
POS = web.AppKey("pos", PosPort)         # the shop's POS data: the in-process POS agent (hub only)
ASSISTANT = web.AppKey("assistant", Assistant)
AICONFIG = web.AppKey("aiconfig", AIConfig)
SPEECH = web.AppKey("speech", SpeechService)
TELEMETRY = web.AppKey("telemetry", Telemetry)
SHOP = web.AppKey("shop", ShopData)
MESSAGING = web.AppKey("messaging", object)
LIMITER = web.AppKey("limiter", object)
CLOUD_AUTH = web.AppKey("cloud_auth", object)       # set only on a shop computer: sign-in is then done by the Munshi server (see cloudauth.py)
USER = web.RequestKey("user", dict)
TOKEN = web.RequestKey("token", str)

AGENT_SEEN_WINDOW_S = 15 * 60
TENANT_ROLES = ("owner", "accountant", "salesman", "viewer")  # display order: the first is the default for new users
MAX_QUESTION_CHARS = 500
MAX_JSON_BYTES = 64 * 1024
MAX_AUDIO_UPLOAD = 10 * 1024 * 1024


class RateLimiter:
    """In-process sliding-window limiter. Per-instance only; shared_state.RedisLimiter has the same interface for several instances."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)

    async def allow(self, key: str, limit: int, window_s: float) -> bool:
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
    if (request.content_length or 0) > MAX_JSON_BYTES:
        raise web.HTTPRequestEntityTooLarge(max_size=MAX_JSON_BYTES, actual_size=request.content_length, text=json.dumps({"error": "Request too large."}), content_type="application/json")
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

        wrapper.required_roles = roles   # read by the route-inventory test, which fails the build for any route with no declared access rule
        return wrapper

    return decorator


# Authentication


def account_of(store: Store, user: dict) -> dict | None:
    """Who a shop computer needs to know about a signed-in shop user to set itself up for them. Operators (no shop) have none."""
    if not user.get("tenant_id"):
        return None
    tenant = store.get_tenant(user["tenant_id"]) or {}
    shop = (store.shops_for_tenant(user["tenant_id"]) or [{}])[0]
    return {"user_id": user["id"], "tenant_id": user["tenant_id"], "tenant_name": tenant.get("name"), "shop_id": shop.get("id"), "shop_name": shop.get("name"),
            "phone": user.get("phone")}


async def login(request: web.Request) -> web.Response:
    store = request.app[STORE]
    if not await request.app[LIMITER].allow(f"login:{request.remote}", 10, 60):
        return _error(429, "Too many attempts. Wait a minute.")
    if (auth := request.app.get(CLOUD_AUTH)) is not None:          # a shop computer never checks a password itself
        return await auth.login(request)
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
    return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}, "account": account_of(store, user)})


async def signup(request: web.Request) -> web.Response:
    """Self-service tenant signup: creates tenant + owner on a trial plan. A shop computer passes it on to the Munshi server."""
    if not await request.app[LIMITER].allow(f"signup:{request.remote}", 5, 3600):
        return _error(429, "Too many signup attempts. Please try again later.")
    if (auth := request.app.get(CLOUD_AUTH)) is not None:
        return await auth.signup(request)
    body = await _json_body(request)
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    shop_name = str(body.get("shop_name") or "").strip()
    phone = str(body.get("phone") or "").strip() or None
    if len(username) < 3 or not re.match(r"^[A-Za-z0-9_\-\.]{3,32}$", username):
        return _error(400, "Username must be 3-32 letters, digits, dots, dashes or underscores.")
    if len(password) < MIN_PASSWORD_LENGTH:
        return _error(400, f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if not shop_name:
        return _error(400, "Please enter your shop name.")
    store = request.app[STORE]
    if store.user_by_username(username):
        return _error(409, "That username is already taken.")
    tenant = store.create_tenant(shop_name, "pilot", quota=50)
    shop = store.create_shop(tenant["id"], shop_name)
    user = store.create_user(tenant["id"], username, await asyncio.to_thread(hash_password, password), "owner")
    if phone:
        store.set_user_profile(user["id"], phone, shop_name)
    store.audit("auth.signup", {"username": username, "shop_name": shop_name, "remote": request.remote},
                actor_id=user["id"], tenant_id=tenant["id"])
    token = store.create_session(user["id"])
    return web.json_response({
        "token": token, "username": username, "role": "owner",
        "tenant_id": tenant["id"], "shop_id": shop["id"], "shop_name": shop_name,
        "account": {"user_id": user["id"], "tenant_id": tenant["id"], "tenant_name": shop_name, "shop_id": shop["id"], "shop_name": shop_name, "phone": phone},
    }, status=201)


@requires("staff", "admin", *TENANT_ROLES)
async def logout(request: web.Request) -> web.Response:
    request.app[STORE].revoke_session(request[TOKEN])
    return web.json_response({"ok": True})


@requires("staff", "admin", *TENANT_ROLES)
async def me(request: web.Request) -> web.Response:
    user, store, pos = request[USER], request.app[STORE], request.app[POS]
    shops = []
    if user["tenant_id"]:
        shops = [{"id": s["id"], "name": s["name"], "online": await pos.is_online(s["id"])} for s in store.shops_for_tenant(user["tenant_id"])]
    out = {"username": user["username"], "role": user["role"], "can": capabilities(user["role"]), "shops": shops,
           "server_role": request.app[SHOP].role,
           "speech": request.app[SPEECH].capabilities(), "languages": list(request.app[AICONFIG].languages)}
    if user["tenant_id"] and request.app[SHOP].role == "cloud":
        # The shared cloud server holds no shop books: the PIN and the shop's settings live in tables that exist only on the shop computer,
        # so reading them here is a crash (no such table: owner_pins) that signed every shop user out of the app straight after logging in.
        out["pin_set"], out["language"] = False, "auto"
    elif user["tenant_id"]:
        owner = user["id"] if user["role"] == "owner" else request.app[SHOP].owner_id(user["tenant_id"])
        out["pin_set"] = bool(owner and request.app[SHOP].has_pin(owner))
        out["language"] = request.app[SHOP].settings(user["tenant_id"]).get("answerLanguage", "auto")
    return web.json_response(out)


# Owner questions


def _respond(out: dict) -> web.Response:
    """A pipeline result becomes an HTTP response. Failures that carry a status keep the {"error"} shape the app already handles."""
    status = out.pop("status_code", None)
    if status:
        return _error(status, out.get("answer", "Something went wrong."))
    return web.json_response(out)


def _pick_shop(request: web.Request, shop_id):
    store, user = request.app[STORE], request[USER]
    return next((s for s in store.shops_for_tenant(user["tenant_id"]) if not shop_id or s["id"] == shop_id), None)


@requires(*TENANT_ROLES)
@requires_feature("ask")
async def ask(request: web.Request) -> web.Response:
    user, store = request[USER], request.app[STORE]
    if not await request.app[LIMITER].allow(f"ask:{user['id']}", 30, 60):
        return _error(429, "Too many questions. Wait a minute.")
    body = await _json_body(request)
    question = str(body.get("question", "")).strip()
    confirm_token = body.get("confirm_token")
    answering_confirmation = isinstance(confirm_token, str) and confirm_token
    if len(question) > MAX_QUESTION_CHARS or (not question and not answering_confirmation):
        return _error(400, f"Ask a question of 1 to {MAX_QUESTION_CHARS} characters.")
    shop = _pick_shop(request, body.get("shop_id"))
    if shop is None:
        return _error(404, "Shop not found.")
    stt = body.get("stt_confidence")
    out = await request.app[ASSISTANT].handle(
        user=user, token=request[TOKEN], tenant=store.get_tenant(user["tenant_id"]), shop=shop, text=question,
        client_stt_confidence=float(stt) if isinstance(stt, (int, float)) and not isinstance(stt, bool) else None,
        client_language=body.get("language") if body.get("language") in request.app[AICONFIG].languages else None,
        thread_id=body.get("thread_id") if isinstance(body.get("thread_id"), str) else None,
        confirm_token=confirm_token if answering_confirmation else None, confirm=body.get("confirm") is True,
        screen=clean_screen(body.get("screen")))
    return _respond(out)


@requires(*TENANT_ROLES)
async def ask_screen(request: web.Request) -> web.Response:
    """The app tells the server what is on screen before a spoken question (audio cannot carry it). Kept for a few minutes, in memory only."""
    body = await _json_body(request)
    screen = clean_screen(body.get("screen"))
    if screen is None:
        return _error(400, "Send screen as an object.")
    request.app[ASSISTANT].remember_screen(request[USER]["id"], screen)
    return web.json_response({"ok": True})


@requires(*TENANT_ROLES)
@requires_feature("voice")
async def ask_voice(request: web.Request) -> web.Response:
    """The same pipeline, starting from a recording: multipart with an `audio` file and optional `shop_id`, `language`, `thread_id`."""
    user, store = request[USER], request.app[STORE]
    if not request.app[SPEECH].can_transcribe:
        return _error(501, "Speech to text is not configured.")
    if not await request.app[LIMITER].allow(f"ask:{user['id']}", 30, 60):
        return _error(429, "Too many questions. Wait a minute.")
    fields, audio, audio_type = {}, None, ""
    try:
        reader = await request.multipart()
        async for part in reader:
            if part.name == "audio":
                audio_type = part.headers.get("Content-Type", "")
                audio = bytes(await part.read(decode=False))
                if len(audio) > MAX_AUDIO_UPLOAD:
                    return _error(413, "The recording is too long.")
            elif part.name in {"shop_id", "language", "thread_id"}:
                fields[part.name] = (await part.text())[:80]
    except (ValueError, AssertionError):
        return _error(400, "Send the recording as multipart form data.")
    if not audio or not _looks_like_audio(audio):
        return _error(415, "That does not look like an audio recording.")
    shop = _pick_shop(request, fields.get("shop_id"))
    if shop is None:
        return _error(404, "Shop not found.")
    out = await request.app[ASSISTANT].handle(
        user=user, token=request[TOKEN], tenant=store.get_tenant(user["tenant_id"]), shop=shop, audio=audio, audio_type=audio_type or "audio/webm",
        client_language=fields.get("language") if fields.get("language") in request.app[AICONFIG].languages else None, thread_id=fields.get("thread_id"))
    return _respond(out)


def _looks_like_audio(data: bytes) -> bool:
    """Magic bytes for the formats browsers record: webm/matroska, ogg, wav, mp4/m4a, mp3, flac, aac."""
    return data[:4] in {b"\x1a\x45\xdf\xa3", b"OggS", b"RIFF", b"fLaC"} or data[4:8] == b"ftyp" or data[:3] == b"ID3" or data[:2] in {b"\xff\xfb", b"\xff\xf1", b"\xff\xf3"}


@requires(*TENANT_ROLES)
async def history(request: web.Request) -> web.Response:
    rows = request.app[STORE].query_history(request[USER]["id"], 30)
    return web.json_response([{k: r[k] for k in ("question", "status", "row_count", "created_at")} for r in rows])


@requires(*TENANT_ROLES)
async def feedback(request: web.Request) -> web.Response:
    """Thumbs up or down, or "that was wrong", on an earlier answer. Feeds the memory feedback loop and the quality metrics."""
    body = await _json_body(request)
    kind, request_id = body.get("kind"), body.get("request_id")
    if kind not in {"up", "down", "correction"} or not isinstance(request_id, str):
        return _error(400, "Send request_id and kind (up, down or correction).")
    if not request.app[ASSISTANT].feedback(request[USER], request_id, kind, str(body.get("detail", ""))[:500] or None):
        return _error(404, "Unknown request.")
    return web.json_response({"ok": True})


@requires(*TENANT_ROLES)
async def speech_status(request: web.Request) -> web.Response:
    return web.json_response(request.app[SPEECH].capabilities())


@requires(*TENANT_ROLES)
async def speech_synthesize(request: web.Request) -> web.StreamResponse:
    """Text to speech for one sentence, sent on as the voice service produces it so playback can start at once.
    Optional request_id attaches the time to the first byte (tts_ms) and the cost to that request in the log."""
    from .llm import Trace
    from .speech import SpeechError, SpeechNotConfigured

    user = request[USER]
    if not await request.app[LIMITER].allow(f"tts:{user['id']}", 120, 60):      # a reply is read a sentence at a time
        return _error(429, "Too many requests. Wait a minute.")
    body = await _json_body(request)
    text, language = str(body.get("text", "")).strip(), body.get("language")
    if not text or len(text) > 2000 or language not in request.app[AICONFIG].languages:
        return _error(400, "Send text (up to 2000 characters) and a language (ur, en, pa or ps).")
    trace = Trace()
    try:
        stream = await request.app[SPEECH].open_stream(text, language, trace=trace)
    except SpeechNotConfigured:
        return _error(501, "Text to speech is not configured.")
    except SpeechError as exc:
        return _error(502, str(exc))
    request_id = body.get("request_id")
    if isinstance(request_id, str) and trace.calls and request.app[TELEMETRY].request_owner(request_id) == user["id"]:
        request.app[TELEMETRY].add_call(request_id, trace.calls[0], "tts_ms")
    resp = web.StreamResponse(headers={"Content-Type": stream.content_type, "Cache-Control": "no-store",
                                       "X-Munshi-Tts-First-Byte-Ms": str(stream.first_byte_ms)})
    await resp.prepare(request)
    try:
        async for chunk in stream.chunks():
            await resp.write(chunk)
        await resp.write_eof()
    except (ConnectionResetError, ConnectionError):
        pass        # the app stopped listening (the owner interrupted the voice)
    finally:
        await stream.close()
    return resp


# Systoso administration


@requires("staff", "admin")
async def list_tenants(request: web.Request) -> web.Response:
    return web.json_response({"tenants": request.app[STORE].list_tenants(), "roles": list(TENANT_ROLES), "min_password_length": MIN_PASSWORD_LENGTH})


@requires("staff", "admin")
async def create_tenant(request: web.Request) -> web.Response:
    body = await _json_body(request)
    name = str(body.get("name", "")).strip()
    quota = body.get("monthly_query_quota", 1000)
    if not 2 <= len(name) <= 120 or not isinstance(quota, int) or quota < 0:
        return _error(400, "A tenant needs a name (2-120 characters) and a non-negative integer quota.")
    tenant = request.app[STORE].create_tenant(name, str(body.get("plan", "pilot"))[:32], quota)
    request.app[STORE].audit("tenant.create", {"tenant_id": tenant["id"], "name": name}, actor_id=request[USER]["id"])
    return web.json_response(tenant, status=201)


@requires("staff", "admin")
async def set_tenant_status(request: web.Request) -> web.Response:
    body = await _json_body(request)
    status, tenant_id = body.get("status"), request.match_info["tenant_id"]
    if status not in {"active", "suspended"} or request.app[STORE].get_tenant(tenant_id) is None:
        return _error(400, "Status must be active or suspended for an existing tenant.")
    request.app[STORE].set_tenant_status(tenant_id, status)
    request.app[STORE].audit("tenant.status", {"status": status}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    # A suspended tenant's shop computers are refused at the AI proxy on their next call: authenticate_agent reads the
    # tenant's status every time, so there is no connection to cut.
    return web.json_response({"ok": True})


@requires("staff", "admin")
async def create_shop(request: web.Request) -> web.Response:
    body, tenant_id = await _json_body(request), request.match_info["tenant_id"]
    name = str(body.get("name", "")).strip()
    if request.app[STORE].get_tenant(tenant_id) is None or not 2 <= len(name) <= 120:
        return _error(400, "Unknown tenant or invalid shop name.")
    shop = request.app[STORE].create_shop(tenant_id, name)
    request.app[STORE].audit("shop.create", {"shop_id": shop["id"], "name": name}, actor_id=request[USER]["id"], tenant_id=tenant_id)
    return web.json_response(shop, status=201)


@requires("staff", "admin")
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


@requires("staff", "admin")
async def set_user_active(request: web.Request) -> web.Response:
    body, user_id, store = await _json_body(request), request.match_info["user_id"], request.app[STORE]
    target = store.get_user(user_id)
    if target is None or target["role"] in {"staff", "admin"} or not isinstance(body.get("active"), bool):
        return _error(400, "Unknown user or invalid value.")
    store.set_user_active(user_id, body["active"])
    store.audit("user.active", {"user_id": user_id, "active": body["active"]}, actor_id=request[USER]["id"], tenant_id=target["tenant_id"])
    return web.json_response({"ok": True})


@requires("staff", "admin")
async def enrollment_code(request: web.Request) -> web.Response:
    store, shop_id = request.app[STORE], request.match_info["shop_id"]
    shop = store.get_shop(shop_id)
    if shop is None:
        return _error(404, "Shop not found.")
    code = store.create_enrollment_code(shop_id)
    store.audit("agent.enrollment_code", {"shop_id": shop_id}, actor_id=request[USER]["id"], tenant_id=shop["tenant_id"])
    return web.json_response({"code": code, "expires_in_hours": 24})


@requires("staff", "admin")
async def list_agents(request: web.Request) -> web.Response:
    # A shop computer is "connected" when it reached the cloud recently (an AI call or an activity line updates
    # last_seen). There is no standing connection to count any more.
    agents, now = request.app[STORE].list_agents(), time.time()
    for agent in agents:
        agent["connected"] = bool(agent.get("last_seen")) and now - float(agent["last_seen"]) < AGENT_SEEN_WINDOW_S
    return web.json_response(agents)


@requires("staff", "admin")
async def revoke_agent(request: web.Request) -> web.Response:
    store, agent_id = request.app[STORE], request.match_info["agent_id"]
    if store.get_agent(agent_id) is None:
        return _error(404, "Agent not found.")
    store.set_agent_status(agent_id, "revoked")          # refused from its next call to the cloud
    store.audit("agent.revoke", {"agent_id": agent_id}, actor_id=request[USER]["id"])
    return web.json_response({"ok": True})


@requires("staff", "admin")
async def usage(request: web.Request) -> web.Response:
    return web.json_response(request.app[STORE].usage_report())


@requires("staff", "admin")
async def audit_log(request: web.Request) -> web.Response:
    return web.json_response(request.app[STORE].audit_entries(200))


# Agent enrollment


async def enroll_agent(request: web.Request) -> web.Response:
    if not await request.app[LIMITER].allow(f"enroll:{request.remote}", 5, 300):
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


@requires(*TENANT_ROLES)
async def conversations(request: web.Request) -> web.Response:
    """The owner's past chats, newest first (only ones with something in them)."""
    memory = request.app[ASSISTANT].memory
    return web.json_response([{"id": t["id"], "title": t["title"] or "", "updated_at": t["updated_at"], "turns": t["turns"]}
                              for t in memory.threads(request[USER]["id"], 50) if t["turns"]])


@requires(*TENANT_ROLES)
async def conversation(request: web.Request) -> web.Response:
    memory, thread_id = request.app[ASSISTANT].memory, request.match_info["thread_id"]
    thread = memory.thread_of(request[USER]["id"], thread_id)
    if not thread:
        return _error(404, "That conversation was not found.")
    messages = memory.messages(thread_id, include_compacted=True)
    out = {"id": thread_id, "messages": [{"id": m["id"], "role": m["role"], "content": m["content"], "created_at": m["created_at"]} for m in messages]}
    # A "did you mean ...?" card still waiting for its answer: handed back so reopening the chat shows its Yes / Change buttons again.
    pending = (memory.working(thread) or {}).get("pending")
    if pending and messages and messages[-1]["role"] == "assistant":
        saved = pending.get("interpretation") or {}
        out["pending"] = {"confirm_token": pending["token"], "answer": messages[-1]["content"], "heard": pending.get("text", ""), "language": saved.get("language", "ur"),
                          "confirm_kind": "action" if saved.get("intent") == "action" else "question"}
    return web.json_response(out)


@requires(*TENANT_ROLES)
async def delete_conversation(request: web.Request) -> web.Response:
    if not request.app[ASSISTANT].memory.delete_thread(request[USER]["id"], request.match_info["thread_id"]):
        return _error(404, "That conversation was not found.")
    request.app[STORE].audit("chat.delete", {"thread": request.match_info["thread_id"]}, actor_id=request[USER]["id"], tenant_id=request[USER]["tenant_id"])
    return web.json_response({"ok": True})


@requires(*TENANT_ROLES)
async def delete_message(request: web.Request) -> web.Response:
    try:
        message_id = int(request.match_info["message_id"])
    except ValueError:
        return _error(400, "Choose a message.")
    if not request.app[ASSISTANT].memory.delete_exchange(request[USER]["id"], request.match_info["thread_id"], message_id):
        return _error(404, "That message was not found.")
    return web.json_response({"ok": True})


async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


def add_routes(app: web.Application) -> None:
    app.router.add_post("/api/auth/login", login)
    app.router.add_post("/api/auth/signup", signup)
    app.router.add_post("/api/auth/logout", logout)
    app.router.add_get("/api/me", me)
    app.router.add_post("/api/ask", ask)
    app.router.add_post("/api/ask/screen", ask_screen)
    app.router.add_get("/api/history", history)
    app.router.add_get("/api/conversations", conversations)
    app.router.add_get("/api/conversations/{thread_id}", conversation)
    app.router.add_delete("/api/conversations/{thread_id}", delete_conversation)
    app.router.add_delete("/api/conversations/{thread_id}/messages/{message_id}", delete_message)
    app.router.add_post("/api/ask/voice", ask_voice)
    app.router.add_post("/api/feedback", feedback)
    app.router.add_get("/api/speech", speech_status)
    app.router.add_post("/api/speech/synthesize", speech_synthesize)
    app.router.add_get("/api/admin/tenants", list_tenants)
    app.router.add_post("/api/admin/tenants", create_tenant)
    app.router.add_post("/api/admin/tenants/{tenant_id}/status", set_tenant_status)
    app.router.add_post("/api/admin/tenants/{tenant_id}/shops", create_shop)
    app.router.add_post("/api/admin/tenants/{tenant_id}/users", create_user)
    app.router.add_post("/api/admin/users/{user_id}/active", set_user_active)
    app.router.add_post("/api/admin/shops/{shop_id}/enrollment-code", enrollment_code)
    app.router.add_get("/api/admin/agents", list_agents)
    app.router.add_post("/api/admin/agents/{agent_id}/revoke", revoke_agent)
    app.router.add_get("/api/admin/usage", usage)
    app.router.add_get("/api/admin/audit", audit_log)
    app.router.add_get("/healthz", health)

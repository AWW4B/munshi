"""Universal POS online service: shop identity, agent access, OpenAI proxy, metadata logs.

It never stores or logs what a shop asks, what the model answers, audio, or business
figures. Requests pass through to OpenAI; only counts, timings and status are kept.

    python service.py                                  run (127.0.0.1:8700)
    python service.py create-account NAME ROLE         platform account, password on stdin
    python service.py shops                            list shops and agent access
    python service.py access SHOP_ID approved|denied|revoked
"""
import asyncio
import hashlib
import json
import os
import re
import secrets
import sys
import time

import httpx
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from pathlib import Path

import store

UPSTREAM = os.environ.get("OPENAI_UPSTREAM", "https://api.openai.com/v1").rstrip("/")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")
# The only calls a shop token can make, and the only models they may name.
CALLS = {"chat/completions": "llm", "audio/transcriptions": "stt", "audio/speech": "tts"}
MODELS = {"gpt-4o-mini", "gpt-4o-mini-transcribe", "gpt-4o-mini-tts"}
# USD per million input/output tokens (text models only).
PRICES = {"gpt-4o-mini": (0.15, 0.60)}
MAX_BYTES = {"llm": 200_000, "stt": 10_000_000, "tts": 20_000}
# Platform roles, highest first, as the existing accounts table names them.
ROLES = {"dev_admin": "Project Owner", "dev_analyst": "Developer", "dev_viewer": "Tester"}
SESSION_HOURS = 12
COOKIE = "upos_platform"

app = FastAPI(title="Universal POS online", docs_url=None, redoc_url=None, openapi_url=None)
_hits: dict = {}


def limit(key: str, most: int, seconds: int):
    now = time.time()
    recent = [t for t in _hits.get(key, []) if now - t < seconds]
    if len(recent) >= most:
        raise HTTPException(429, "Too many requests. Try again later.")
    _hits[key] = recent + [now]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600_000)
    return f"pbkdf2${salt}${key.hex()}"


def check_password(password: str, stored: str) -> bool:
    parts = stored.split("$")
    return len(parts) == 3 and secrets.compare_digest(hash_password(password, parts[1]), stored)


@app.middleware("http")
async def headers(request: Request, call_next):
    if int(request.headers.get("content-length") or 0) > MAX_BYTES["stt"] + 100_000:
        return JSONResponse({"detail": "Request is too large."}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/cloud/health")
def health():
    store.core.one("SELECT COUNT(*) AS n FROM schema_migrations")
    return {"ok": True}


# ---------------------------------------------------------------- shop computers
@app.post("/cloud/v1/shops/register")
def register(request: Request, payload: dict = Body(...)):
    limit(f"register:{request.client.host}", 5, 3600)
    name = str(payload.get("shop_name") or "").strip()[:120]
    if not name:
        raise HTTPException(400, "Shop name is required.")
    token = "upos_" + secrets.token_urlsafe(32)
    tenant, shop, agent, now = (f"upos_{k}_{secrets.token_hex(8)}" if k else time.time()
                                for k in ("t", "s", "a", ""))
    with store.core.tx() as db:
        db.run("INSERT INTO tenants(id,name,plan,monthly_query_quota,status,created_at) "
               "VALUES(:id,:name,'upos',0,'active',:at)", id=tenant, name=name, at=now)
        db.run("INSERT INTO shops(id,tenant_id,name,created_at) VALUES(:id,:tenant,:name,:at)",
               id=shop, tenant=tenant, name=name, at=now)
        db.run("INSERT INTO agents(id,shop_id,token_hash,status,created_at) "
               "VALUES(:id,:shop,:hash,'not_requested',:at)",
               id=agent, shop=shop, hash=digest(token), at=now)
    return {"shop_id": shop, "token": token}


def shop_agent(request: Request) -> dict:
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    row = token and store.core.one(
        "SELECT a.id, a.shop_id, a.status, s.tenant_id FROM agents a JOIN shops s ON s.id=a.shop_id "
        "WHERE a.token_hash=:hash", hash=digest(token))
    if not row:
        raise HTTPException(401, "This computer is not registered.")
    return row


@app.get("/cloud/v1/agent/access")
def access(agent=Depends(shop_agent)):
    store.core.run("UPDATE agents SET last_seen=:at WHERE id=:id", at=time.time(), id=agent["id"])
    return {"state": agent["status"], "shop_id": agent["shop_id"]}


@app.post("/cloud/v1/agent/access/request")
def request_access(agent=Depends(shop_agent)):
    # A revoked or denied shop may ask again; only a platform account can approve.
    if agent["status"] != "approved":
        store.core.run("UPDATE agents SET status='pending' WHERE id=:id", id=agent["id"])
    return {"state": "approved" if agent["status"] == "approved" else "pending"}


@app.post("/cloud/v1/events")
def events(payload: dict = Body(...), agent=Depends(shop_agent)):
    """Queued activity metadata from a shop computer. Free text is not accepted."""
    limit(f"events:{agent['id']}", 30, 60)
    stored = 0
    for item in (payload.get("events") or [])[:200]:
        name = str(item.get("event") or "")
        if name not in ("agent.help", "agent.open_screen", "agent.query", "agent.action"):
            continue
        store.logs.run(
            "INSERT INTO agent_events(created_at,agent_id,tenant_id,shop_id,severity,event) "
            "VALUES(:at,:agent,:tenant,:shop,:severity,:event)",
            at=float(item.get("at") or time.time()), agent=agent["id"], tenant=agent["tenant_id"],
            shop=agent["shop_id"], severity="info" if item.get("ok") else "error", event=name)
        stored += 1
    return {"stored": stored}


# ---------------------------------------------------------------- OpenAI proxy
def record(agent, kind, model, status, started, usage=None):
    tokens_in = int((usage or {}).get("prompt_tokens") or 0)
    tokens_out = int((usage or {}).get("completion_tokens") or 0)
    price_in, price_out = PRICES.get(model, (0, 0))
    try:  # logging is best effort: a Logs outage must not stop the shop
        store.logs.run(
            "INSERT INTO ai_calls(request_id,created_at,component,provider,model,status,"
            "input_tokens,output_tokens,total_ms,cost_usd) VALUES"
            "(:request,:at,:component,'openai',:model,:status,:tin,:tout,:ms,:cost)",
            request=f"{agent['shop_id']}:{secrets.token_hex(6)}", at=time.time(), component=kind,
            model=model, status=status, tin=tokens_in, tout=tokens_out,
            ms=int((time.time() - started) * 1000),
            cost=round((tokens_in * price_in + tokens_out * price_out) / 1e6, 6))
    except Exception as exc:  # noqa: BLE001
        print(f"log write failed: {type(exc).__name__}", file=sys.stderr)


@app.post("/cloud/v1/openai/v1/{path:path}")
async def proxy(path: str, request: Request, agent=Depends(shop_agent)):
    kind = CALLS.get(path)
    if not kind:
        raise HTTPException(404, "Unknown call.")
    if agent["status"] != "approved":
        raise HTTPException(403, f"Agent access is {agent['status'].replace('_', ' ')}.")
    limit(f"ai:{agent['id']}", 30, 60)
    body = await request.body()
    if len(body) > MAX_BYTES[kind]:
        raise HTTPException(413, "Request is too large.")
    content_type = request.headers.get("content-type", "")
    if kind == "stt":
        # Exactly one model field, so a second one cannot slip a costlier model past.
        named = re.findall(rb'name="model"\r\n\r\n([^\r\n]*)', body)
        model = named[0].decode("ascii", "replace") if len(named) == 1 and body.count(b'name="model"') == 1 else None
    else:
        try:
            data = json.loads(body)
            model = data.get("model")
        except (ValueError, AttributeError):
            raise HTTPException(400, "Invalid request.")
        if kind == "llm":
            if data.get("stream"):
                raise HTTPException(400, "Streaming is not available yet.")
            data["max_tokens"] = min(int(data.get("max_tokens") or 1000), 1500)
            data["store"] = False
            body = json.dumps(data).encode()
    if model not in MODELS:
        raise HTTPException(400, "That model is not allowed.")
    if not OPENAI_KEY:
        raise HTTPException(503, "The assistant is not configured on the server.")
    started = time.time()
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            upstream = await client.post(f"{UPSTREAM}/{path}", content=body, headers={
                "Authorization": f"Bearer {OPENAI_KEY}", "Content-Type": content_type})
    except httpx.HTTPError:
        record(agent, kind, model, "unreachable", started)
        raise HTTPException(502, "The AI provider could not be reached.")
    ok = upstream.status_code == 200
    usage = None
    if ok and kind == "llm":
        usage = upstream.json().get("usage")
    record(agent, kind, model, "ok" if ok else f"http_{upstream.status_code}", started, usage)
    if not ok:  # provider error bodies can echo the request or account details
        raise HTTPException(502, "The AI provider rejected the request.")
    return Response(upstream.content, media_type=upstream.headers.get("content-type"))


# ---------------------------------------------------------------- relay
# A byte pipe between a paired phone and its Shop PC when they cannot reach each other
# directly. TLS runs end to end inside it (the phone pins the PC's certificate), so the
# frames are opaque here. Nothing is stored or logged; each side is buffered one frame.
HUB_OFFLINE, BUSY = 4404, 4429
MAX_PIPES = 8
FRAME = 65_536
_hubs: dict = {}    # shop id -> the PC's control socket
_waiting: dict = {}  # pipe id -> (shop id, future for the PC's data socket, done event)


def _socket_agent(socket: WebSocket):
    token = socket.headers.get("authorization", "").removeprefix("Bearer ").strip()
    return token and store.core.one("SELECT shop_id FROM agents WHERE token_hash=:hash", hash=digest(token))


@app.websocket("/cloud/v1/relay/hub")
async def relay_hub(socket: WebSocket):
    """The Shop PC's control connection: told when a phone wants in."""
    agent = await asyncio.to_thread(_socket_agent, socket)
    if not agent:
        await socket.close(code=4401)
        return
    await socket.accept()
    shop = agent["shop_id"]
    _hubs[shop] = socket
    try:
        while True:
            await socket.receive_text()  # keep-alives
    except WebSocketDisconnect:
        pass
    finally:
        if _hubs.get(shop) is socket:
            del _hubs[shop]


async def _pump(source: WebSocket, target: WebSocket):
    while True:
        frame = await source.receive_bytes()
        if len(frame) > FRAME:
            return
        await target.send_bytes(frame)  # waits for the other side: no queue builds up here


@app.websocket("/cloud/v1/relay/phone/{shop_id}")
async def relay_phone(socket: WebSocket, shop_id: str):
    await socket.accept()
    hub = _hubs.get(shop_id)
    if not hub:
        await socket.close(code=HUB_OFFLINE)
        return
    if sum(1 for s, _, _ in _waiting.values() if s == shop_id) >= MAX_PIPES:
        await socket.close(code=BUSY)
        return
    pipe = secrets.token_urlsafe(18)
    arrived, done = asyncio.get_running_loop().create_future(), asyncio.Event()
    _waiting[pipe] = (shop_id, arrived, done)
    try:
        await hub.send_text(pipe)
        other = await asyncio.wait_for(arrived, 15)
        tasks = [asyncio.create_task(_pump(socket, other)), asyncio.create_task(_pump(other, socket))]
        finished, unfinished = await asyncio.wait(tasks, timeout=900, return_when=asyncio.FIRST_COMPLETED)
        if finished == {tasks[1]}:
            # The computer is done but bytes may still be on their way to a slow phone, and closing
            # now would drop them. The phone hangs up when it has its answer.
            await asyncio.wait([tasks[0]], timeout=180)
        for task in unfinished:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for side in (socket, other):
            try:
                await side.close()
            except RuntimeError:
                pass
    except (asyncio.TimeoutError, WebSocketDisconnect, RuntimeError):
        try:
            await socket.close(code=HUB_OFFLINE)
        except RuntimeError:
            pass
    finally:
        done.set()
        _waiting.pop(pipe, None)


@app.websocket("/cloud/v1/relay/data/{pipe}")
async def relay_data(socket: WebSocket, pipe: str):
    agent = await asyncio.to_thread(_socket_agent, socket)
    entry = _waiting.get(pipe)
    if not agent or not entry or entry[0] != agent["shop_id"] or entry[1].done():
        await socket.close(code=4401)
        return
    await socket.accept()
    entry[1].set_result(socket)
    await entry[2].wait()


# ---------------------------------------------------------------- platform
def may_approve(user: dict) -> bool:
    """The Project Owner, or a Developer the Project Owner has granted the right."""
    if user["role"] == "dev_admin":
        return True
    if user["role"] != "dev_analyst":
        return False
    # the value is a large-text column: read it, never compare it in SQL
    row = store.core.one("SELECT value FROM dev_settings WHERE key=:k", k=f"upos_approver:{user['id']}")
    return bool(row) and row["value"] == "1"

def platform_user(request: Request) -> dict:
    token = request.cookies.get(COOKIE, "")
    row = token and store.core.one(
        "SELECT u.id, u.username, u.role FROM dev_sessions s JOIN dev_users u ON u.id=s.user_id "
        "WHERE s.token_hash=:hash AND s.revoked=0 AND s.expires_at>:now AND u.active=1",
        hash=digest(token), now=time.time())
    if not row:
        raise HTTPException(401, "Please sign in.")
    return row


@app.post("/cloud/v1/platform/login")
def login(request: Request, response: Response, payload: dict = Body(...)):
    username = str(payload.get("username") or "").strip().lower()
    limit(f"login:{request.client.host}", 10, 300)
    row = store.core.one("SELECT * FROM dev_users WHERE username=:u AND active=1", u=username)
    now = time.time()
    if row and row["locked_until"] > now:
        raise HTTPException(429, "Too many failed sign-ins. Try again later.")
    if not row or not check_password(str(payload.get("password") or ""), row["password_hash"]):
        if row:
            failed = row["failed_logins"] + 1
            store.core.run("UPDATE dev_users SET failed_logins=:f, locked_until=:l WHERE id=:id",
                           f=failed % 5, l=now + 900 if failed >= 5 else 0, id=row["id"])
        raise HTTPException(401, "Wrong username or password.")
    token = secrets.token_urlsafe(32)
    store.core.run("UPDATE dev_users SET failed_logins=0 WHERE id=:id", id=row["id"])
    store.core.run("INSERT INTO dev_sessions(token_hash,user_id,created_at,expires_at,revoked) "
                   "VALUES(:h,:u,:at,:exp,0)", h=digest(token), u=row["id"], at=now,
                   exp=now + SESSION_HOURS * 3600)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/cloud",
                        secure=request.url.scheme == "https", max_age=SESSION_HOURS * 3600)
    return {"username": row["username"], "role": ROLES[row["role"]]}


@app.post("/cloud/v1/platform/logout")
def logout(request: Request, response: Response):
    store.core.run("UPDATE dev_sessions SET revoked=1 WHERE token_hash=:h",
                   h=digest(request.cookies.get(COOKIE, "")))
    response.delete_cookie(COOKIE, path="/cloud")
    return {"ok": True}


def shop_list() -> list:
    shops = store.core.all(
        "SELECT s.id, s.name, a.status, a.last_seen, s.created_at FROM agents a "
        "JOIN shops s ON s.id=a.shop_id WHERE s.id LIKE 'upos!_%' ESCAPE '!' ORDER BY s.created_at DESC")
    usage = store.logs.all(
        "SELECT SUBSTR(request_id,1,23) AS shop_id, COUNT(*) AS calls, SUM(input_tokens) AS tin, "
        "SUM(output_tokens) AS tout, SUM(cost_usd) AS cost FROM ai_calls "
        "WHERE request_id LIKE 'upos!_s!_%' ESCAPE '!' GROUP BY SUBSTR(request_id,1,23)")
    by_shop = {u["shop_id"]: u for u in usage}
    for shop in shops:
        u = by_shop.get(shop["id"], {})
        shop.update(calls=u.get("calls") or 0, tokens_in=u.get("tin") or 0,
                    tokens_out=u.get("tout") or 0, cost_usd=u.get("cost") or 0)
    return shops


@app.get("/cloud/v1/platform/shops")
def shops(user=Depends(platform_user)):
    return {"user": {"username": user["username"], "role": ROLES[user["role"]]},
            "can_approve": may_approve(user), "developers": developers() if user["role"] == "dev_admin" else [],
            "shops": shop_list()}


def set_access(shop_id: str, state: str, actor: str):
    if state not in ("approved", "denied", "revoked"):
        raise HTTPException(400, "Choose approved, denied or revoked.")
    if not store.core.one("SELECT 1 AS x FROM agents WHERE shop_id=:s", s=shop_id):
        raise HTTPException(404, "Shop not found.")
    with store.core.tx() as db:
        db.run("UPDATE agents SET status=:state WHERE shop_id=:s", state=state, s=shop_id)
        db.run("INSERT INTO dev_audit(actor_id,action,target,created_at) VALUES(:a,:act,:t,:at)",
               a=actor, act=f"agent_access.{state}", t=shop_id, at=time.time())


@app.post("/cloud/v1/platform/shops/{shop_id}/access")
def decide(shop_id: str, request: Request, payload: dict = Body(...), user=Depends(platform_user)):
    if not may_approve(user):
        raise HTTPException(403, "You may not change agent access.")
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON only.")
    set_access(shop_id, str(payload.get("state")), user["id"])
    return {"ok": True}


def developers() -> list:
    rows = store.core.all("SELECT id, username, role, active, failed_logins, locked_until, created_at "
                          "FROM dev_users WHERE role='dev_analyst' AND active=1 ORDER BY username")
    return [{"id": r["id"], "username": r["username"],
             "can_approve": may_approve({"id": r["id"], "role": "dev_analyst"})} for r in rows]


@app.post("/cloud/v1/platform/developers/{user_id}/approver")
def grant(user_id: str, request: Request, payload: dict = Body(...), user=Depends(platform_user)):
    if user["role"] != "dev_admin":
        raise HTTPException(403, "Only the Project Owner can grant this.")
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON only.")
    if user_id not in [d["id"] for d in developers()]:
        raise HTTPException(404, "Developer not found.")
    key, value = f"upos_approver:{user_id}", "1" if payload.get("allowed") else "0"
    with store.core.tx() as db:
        db.run("DELETE FROM dev_settings WHERE key=:k", k=key)
        db.run("INSERT INTO dev_settings(key,value,updated_at) VALUES(:k,:v,:at)", k=key, v=value, at=time.time())
        db.run("INSERT INTO dev_audit(actor_id,action,target,created_at) VALUES(:a,:act,:t,:at)",
               a=user["id"], act=f"approver.{'granted' if value == '1' else 'removed'}", t=user_id, at=time.time())
    return {"ok": True}


STATIC = Path(__file__).resolve().parent


@app.get("/cloud/platform")
def page():
    return HTMLResponse((STATIC / "platform.html").read_text(encoding="utf-8"), headers={
        "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'"})


@app.get("/cloud/platform.js")
def script():
    return Response((STATIC / "platform.js").read_bytes(), media_type="text/javascript")


# ---------------------------------------------------------------- command line
def main(args: list):
    if not args:
        import uvicorn
        uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("UPOS_PORT", "8700")),
                    access_log=False, log_level="warning",
                    ws_ping_interval=30, ws_ping_timeout=180)  # pongs wait behind data on slow links
    elif args[0] == "create-account" and len(args) == 3 and args[2] in ROLES:
        import getpass
        password = getpass.getpass("Password: ") if sys.stdin.isatty() else sys.stdin.readline().strip()
        if len(password) < 10:
            sys.exit("Use at least 10 characters.")
        store.core.run(
            "INSERT INTO dev_users(id,username,password_hash,role,active,failed_logins,locked_until,created_at) "
            "VALUES(:id,:u,:p,:r,1,0,0,:at)", id=f"upos_d_{secrets.token_hex(8)}", u=args[1].lower(),
            p=hash_password(password), r=args[2], at=time.time())
        print(f"created {args[1].lower()} ({ROLES[args[2]]})")
    elif args == ["shops"]:
        for s in shop_list():
            print(s["id"], s["status"], s["calls"], s["name"])
    elif args[0] == "access" and len(args) == 3:
        set_access(args[1], args[2], "command-line")
        print("ok")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

"""Standalone AI agent (pos-agent) accounts: AI-only signup/signin and the
platform-supervised AI engine.

An agent customer is NOT a POS tenant: no business, no users, no shop data.
They create an account straight from the agent app, get a bearer token, and
use the platform's LLM key for SQL generation / answer narration while their
data and database credentials never leave their machine. The Platform Console
(/admin) sees every agent record and its full AI usage trail.
"""
import hashlib
import re
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from .. import agentai, audit
from ..db import connect, shop_now
from ..security import hash_password, verify_password
from .deps import current_user, super_only

router = APIRouter(prefix="/api/agent", tags=["agents"])
super_router = APIRouter(prefix="/api/super/agents", tags=["agents"],
                         dependencies=[Depends(super_only)])

_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")

# ---------------------------------------------------------------------------
# Public endpoint abuse guard (in-memory, per IP): signup/login only.
# ---------------------------------------------------------------------------
_HITS: dict = defaultdict(lambda: deque(maxlen=16))
_WINDOW_S, _MAX = 300.0, 10


def _throttle(ip: str) -> None:
    now = time.time()
    hits = _HITS[ip]
    while hits and now - hits[0] > _WINDOW_S:
        hits.popleft()
    if len(hits) >= _MAX:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    hits.append(now)


def _token() -> str:
    return "ua_" + secrets.token_urlsafe(24)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _issue_token(conn, agent_id: int) -> str:
    token = _token()
    conn.execute("UPDATE agents SET token_hash=? WHERE id=?",
                 (_hash(token), agent_id))
    return token


class SignupBody(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=200)
    email: str = Field(default="", max_length=200)
    db_kind: str = Field(default="", max_length=30)
    db_target: str = Field(default="", max_length=200)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=200)


class HeartbeatBody(BaseModel):
    db_kind: str = Field(default="", max_length=30)
    db_target: str = Field(default="", max_length=200)


class SqlBody(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    dialect: str = Field(default="sqlite", max_length=30)
    context: str = Field(default="", max_length=12000)


class AnswerBody(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    columns: list = []
    rows: list = []


def _auth_agent(authorization: str | None = Header(default=None)) -> dict:
    """Bearer-token auth for agent API calls. Never accepts POS sessions."""
    token = (authorization or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token.startswith("ua_") or len(token) < 16:
        raise HTTPException(401, "Agent token required. Sign in from the agent app.")
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM agents WHERE token_hash=?",
                           (_hash(token),)).fetchone()
        if not row:
            raise HTTPException(401, "Agent token is invalid or expired.")
        if not row["is_active"]:
            raise HTTPException(403, "This agent account is deactivated. "
                                     "Contact the platform administrator.")
        conn.execute("UPDATE agents SET last_seen=? WHERE id=?",
                     (shop_now(), row["id"]))
        conn.commit()
        return dict(row)
    finally:
        conn.close()


@router.get("/health")
def health():
    return {"ok": True, "service": "universapos-agent-ai"}
def _ip(request: Request) -> str:
    return (request.client.host if request and request.client else "") or "global"


@router.post("/signup")
def signup(body: SignupBody, request: Request):
    """Create an AI-only agent account. Public — this IS the agent's signup."""
    _throttle(_ip(request))
    name = body.name.strip()
    username = body.username.strip().lower()
    if not _USERNAME_RE.match(username):
        raise HTTPException(400, "Username must be 3-40 characters: lowercase "
                                 "letters, digits, dots, dashes or underscores.")
    if body.password.strip() != body.password or len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    conn = connect()
    try:
        if conn.execute("SELECT 1 FROM agents WHERE username=?",
                        (username,)).fetchone():
            raise HTTPException(409, "That username is already taken.")
        if conn.execute("SELECT 1 FROM users WHERE username=?",
                        (username,)).fetchone():
            raise HTTPException(409, "That username is already taken.")
        cur = conn.execute(
            "INSERT INTO agents(name, username, password_hash, email, db_kind, "
            "db_target, is_active, created_at) VALUES(?,?,?,?,?,?,1,?)",
            (name, username, hash_password(body.password),
             body.email.strip(), body.db_kind.strip(), body.db_target.strip(),
             shop_now()))
        conn.commit()
        agent_id = cur.lastrowid
        token = _issue_token(conn, agent_id)
        conn.commit()
        audit.log(conn, None, "create", "agent", agent_id,
                  {"username": username, "name": name, "source": "agent-signup"})
        conn.commit()
        return {"ok": True, "agent_id": agent_id, "token": token,
                "username": username, "name": name,
                "note": "Keep this token safe — it is shown once. Your AI "
                        "account is now visible in the UniversaPOS admin console."}
    finally:
        conn.close()


@router.post("/login")
def login(body: LoginBody, request: Request):
    """Sign in and rotate the bearer token (old token stops working)."""
    _throttle(_ip(request))
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM agents WHERE username=?",
                           (body.username.strip().lower(),)).fetchone()
        if not row or not verify_password(body.password, row["password_hash"]):
            raise HTTPException(401, "Wrong username or password.")
        if not row["is_active"]:
            raise HTTPException(403, "This agent account is deactivated. "
                                     "Contact the platform administrator.")
        token = _issue_token(conn, row["id"])
        conn.execute("UPDATE agents SET last_seen=? WHERE id=?",
                     (shop_now(), row["id"]))
        conn.commit()
        return {"ok": True, "token": token, "username": row["username"],
                "name": row["name"]}
    finally:
        conn.close()


@router.get("/me")
def me(agent: dict = Depends(_auth_agent)):
    return {"agent_id": agent["id"], "username": agent["username"],
            "name": agent["name"], "db_kind": agent["db_kind"],
            "db_target": agent["db_target"], "is_active": bool(agent["is_active"]),
            "questions": agent["questions"], "created_at": agent["created_at"]}


@router.post("/heartbeat")
def heartbeat(body: HeartbeatBody, agent: dict = Depends(_auth_agent)):
    """The agent reports which database it is connected to (kind + public
    target label only — never credentials, never a full URL with password)."""
    conn = connect()
    try:
        conn.execute("UPDATE agents SET db_kind=?, db_target=?, last_seen=? "
                     "WHERE id=?", (body.db_kind.strip(), body.db_target.strip(),
                                    shop_now(), agent["id"]))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.post("/sql")
def sql(body: SqlBody, agent: dict = Depends(_auth_agent)):
    """Platform-side NL -> SQL for the agent's own database. The agent
    validates and executes the returned SELECT locally, read-only."""
    from ..db import get_setting  # noqa: F401 — platform_key may use settings
    sql_text = agentai.generate_sql(agent, body.question, body.dialect,
                                    body.context)
    return {"sql": sql_text, "dialect": body.dialect}


@router.post("/answer")
def answer(body: AnswerBody, agent: dict = Depends(_auth_agent)):
    """Narrate the agent's local query result in the shopkeeper's language.
    Rows are processed transiently and never stored."""
    text = agentai.narrate(agent, body.question, body.columns, body.rows)
    return {"answer": text}


# ---------------------------------------------------------------------------
# Platform Console endpoints (/admin -> AI Agents page)
# ---------------------------------------------------------------------------
@super_router.get("")
def list_agents(user=Depends(current_user)):
    conn = connect()
    try:
        items = []
        for r in conn.execute(
                "SELECT id, name, username, email, db_kind, db_target, "
                "is_active, questions, tokens, cost_usd, created_at, last_seen "
                "FROM agents ORDER BY id").fetchall():
            items.append({**dict(r), "is_active": bool(r["is_active"])})
        return {"items": items,
                "totals": {
                    "agents": len(items),
                    "active": sum(1 for i in items if i["is_active"]),
                    "questions": sum(i["questions"] for i in items),
                    "tokens": sum(i["tokens"] for i in items),
                    "cost_usd": round(sum(i["cost_usd"] for i in items), 6)}}
    finally:
        conn.close()


@super_router.get("/{agent_id}")
def agent_detail(agent_id: int, user=Depends(current_user)):
    conn = connect()
    try:
        row = conn.execute(
            "SELECT id, name, username, email, db_kind, db_target, is_active, "
            "questions, tokens, cost_usd, created_at, last_seen FROM agents "
            "WHERE id=?", (agent_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Agent not found.")
    finally:
        conn.close()
    # Recent AI trail entries for this agent (platform-side LLM usage only).
    import json
    path = agentai.ANALYTICS_PATH
    recent = []
    if path.is_file():
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except ValueError:
                        continue
                    if rec.get("source") == "agent" and rec.get("agent_id") == agent_id:
                        recent.append(rec)
        except OSError:
            pass
    return {"agent": {**dict(row), "is_active": bool(row["is_active"])},
            "recent": [{k: v for k, v in r.items() if k not in ("question", "sql", "answer", "tables")}
                       for r in recent[-100:][::-1]]}


class ActiveBody(BaseModel):
    active: bool


@super_router.put("/{agent_id}/active")
def set_active(agent_id: int, body: ActiveBody = Body(...),
               user=Depends(current_user)):
    conn = connect()
    try:
        if not conn.execute("SELECT 1 FROM agents WHERE id=?",
                            (agent_id,)).fetchone():
            raise HTTPException(404, "Agent not found.")
        if body.active:
            conn.execute("UPDATE agents SET is_active=1 WHERE id=?", (agent_id,))
        else:
            # Deactivating also revokes the token: the agent must sign in
            # again (and will be refused) until re-activated.
            conn.execute("UPDATE agents SET is_active=0, token_hash='' "
                         "WHERE id=?", (agent_id,))
        conn.commit()
        audit.log(conn, user["id"], "update", "agent", agent_id,
                  {"is_active": body.active})
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "is_active": body.active}

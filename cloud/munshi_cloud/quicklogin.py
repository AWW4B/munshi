"""Quick login: a signed-in computer shows a QR code, and a phone that scans it is signed in as the same account.

    POST /api/auth/link/start   a signed-in shop user asks for a code. Answers {code, expires_in}. The page builds the QR from it.
    POST /api/auth/link/claim   the phone sends the code and gets a session for that user, exactly as if it had typed the password.

Why it is safe to hand out, and what makes every code different:

  * The code is 32 random bytes from the operating system's secure generator (secrets.token_urlsafe(32)). Two computers, two users, or one
    user asking twice cannot get the same code: a collision has a probability around 2^-256, and the table's key is the code's hash, so
    the database would refuse a duplicate in any case (the insert is retried with a fresh code).
  * Only a SHA-256 hash of the code is stored, so a copy of the database is not a set of working codes.
  * It works ONCE and for FIVE MINUTES. The redeeming UPDATE (`used_at IS NULL AND expires_at > now`) is atomic, so two phones scanning the
    same code cannot both get in. A user's earlier unused code is cancelled when they ask for a new one.
  * It only ever signs in a shop account (owner, accountant, salesman, viewer): never staff or admin, and only if the user and the shop are
    still active at the moment of scanning. Operators sign in with a password at /admin/.
  * Asking for a code needs a signed-in session; redeeming one is rate limited per address, and every use is written to the audit log.
  * The QR carries the code in the part of the address after '#', which the browser never sends to a server, so it is not in access logs.

Everything a wrong, expired, used, cancelled or unknown code does looks the same to the caller (401, one message).
"""

from __future__ import annotations

import logging
import secrets
import time

from aiohttp import web

from .api import LIMITER, STORE, TENANT_ROLES, USER, _error, _json_body, requires
from .security import hash_token

log = logging.getLogger("munshi.quicklogin")

CODE_TTL_S = 5 * 60
MAX_CODE_CHARS = 80
UNUSABLE = "This code has expired or was already used. Make a new one on your computer."

SCHEMA = """
CREATE TABLE IF NOT EXISTS login_links (
    code_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), created_at REAL NOT NULL,
    expires_at REAL NOT NULL, used_at REAL);
CREATE INDEX IF NOT EXISTS login_links_user ON login_links(user_id);
"""


def new_code() -> str:
    return secrets.token_urlsafe(32)


@requires(*TENANT_ROLES)
async def start(request: web.Request) -> web.Response:
    user, store = request[USER], request.app[STORE]
    if not await request.app[LIMITER].allow(f"link-start:{user['id']}", 20, 3600):
        return _error(429, "Too many codes. Please try again later.")
    now = time.time()
    for attempt in range(3):                                           # a duplicate is not going to happen; if it ever did, ask again
        code = new_code()
        try:
            with store._tx() as c:
                c.execute("UPDATE login_links SET used_at = ? WHERE user_id = ? AND used_at IS NULL", (now, user["id"]))      # cancel the earlier code
                c.execute("INSERT INTO login_links (code_hash, user_id, created_at, expires_at, used_at) VALUES (?,?,?,?,NULL)",
                          (hash_token(code), user["id"], now, now + CODE_TTL_S))
            break
        except Exception:      # noqa: BLE001 - only a duplicate key is expected; anything else is raised on the last try
            if attempt == 2:
                raise
    store.audit("login_link.create", {"username": user["username"]}, actor_id=user["id"], tenant_id=user["tenant_id"])
    return web.json_response({"code": code, "expires_in": CODE_TTL_S})


async def claim(request: web.Request) -> web.Response:
    app, store = request.app, request.app[STORE]
    if not await app[LIMITER].allow(f"link-claim:{request.remote}", 10, 60):
        return _error(429, "Too many attempts. Wait a minute.")
    body = await _json_body(request)
    code = str(body.get("code", "")).strip()
    if not code or len(code) > MAX_CODE_CHARS:
        return _error(401, UNUSABLE)
    digest, now = hash_token(code), time.time()
    with store._tx() as c:      # one statement decides: a code is spent by exactly one caller, and only while it is still valid
        redeemed = c.execute("UPDATE login_links SET used_at = ? WHERE code_hash = ? AND used_at IS NULL AND expires_at > ?", (now, digest, now)).rowcount
    if redeemed != 1:
        return _error(401, UNUSABLE)
    row = store._one("SELECT user_id FROM login_links WHERE code_hash = ?", (digest,))
    user = store.get_user(row["user_id"]) if row else None
    tenant = store.get_tenant(user["tenant_id"]) if user and user["tenant_id"] else None
    if not user or not user["active"] or user["role"] not in TENANT_ROLES or not tenant or tenant["status"] != "active":
        return _error(401, UNUSABLE)
    token = store.create_session(user["id"])
    store.audit("login_link.claim", {"username": user["username"], "remote": request.remote}, actor_id=user["id"], tenant_id=user["tenant_id"])
    return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})


def purge_expired(store, now: float | None = None) -> int:
    """Codes are useless five minutes after they are made; keep a day for the audit trail's sake and then drop the rows."""
    with store._tx() as c:
        return c.execute("DELETE FROM login_links WHERE expires_at < ?", ((now or time.time()) - 24 * 3600,)).rowcount


def add_quick_login_routes(app: web.Application) -> None:
    app[STORE].extend(SCHEMA)
    app.router.add_post("/api/auth/link/start", start)
    app.router.add_post("/api/auth/link/claim", claim)

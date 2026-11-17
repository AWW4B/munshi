"""Developer portal authentication, roles and audit trail.

Completely separate from shop and staff accounts: its own tables, its own session tokens, its own roles. A shop-app or staff token
is worthless here, and a developer token is worthless on the shop API.

  dev_viewer    dashboards and aggregates only
  dev_analyst   + the request list and request detail with redacted text
  dev_admin     + raw conversation content (a stated reason is required and audited), runtime settings, evals, developer accounts, the audit log
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import time
import uuid
from functools import wraps

from aiohttp import web

from ..api import LIMITER, STORE
from ..security import DUMMY_PASSWORD_HASH, MAX_USERNAME_LENGTH, MIN_PASSWORD_LENGTH, hash_password, hash_token, new_token, verify_password

ROLES = ("dev_viewer", "dev_analyst", "dev_admin")
RANK = {role: i for i, role in enumerate(ROLES)}
SESSION_TTL_S = 8 * 3600
MAX_FAILED = 5
LOCKOUT_S = 15 * 60

DEV_USER = web.RequestKey("dev_user", dict)

SCHEMA = """
CREATE TABLE IF NOT EXISTS dev_users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('dev_viewer','dev_analyst','dev_admin')), active INTEGER NOT NULL DEFAULT 1,
    failed_logins INTEGER NOT NULL DEFAULT 0, locked_until REAL NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS dev_sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES dev_users(id), created_at REAL NOT NULL, expires_at REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dev_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id TEXT, action TEXT NOT NULL, target TEXT, reason TEXT, ip TEXT, created_at REAL NOT NULL);
CREATE TRIGGER IF NOT EXISTS dev_audit_no_update BEFORE UPDATE ON dev_audit BEGIN SELECT RAISE(ABORT, 'dev_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS dev_audit_no_delete BEFORE DELETE ON dev_audit BEGIN SELECT RAISE(ABORT, 'dev_audit is append-only'); END;
CREATE TABLE IF NOT EXISTS dev_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
"""


def enabled() -> bool:
    return os.environ.get("MUNSHI_DEV_PORTAL", "").strip().lower() in {"1", "true", "yes", "on"}


def allowed_networks() -> list:
    raw = os.environ.get("MUNSHI_DEV_ALLOWED_IPS", "")
    return [ipaddress.ip_network(part.strip(), strict=False) for part in raw.split(",") if part.strip()]


def ip_allowed(remote: str | None) -> bool:
    networks = allowed_networks()
    if not networks:
        return True
    try:
        address = ipaddress.ip_address(remote or "")
    except ValueError:
        return False
    return any(address in net for net in networks)


class DevAuth:
    def __init__(self, store):
        self.store = store
        store.extend(SCHEMA)

    # ---------- accounts ----------
    def create_user(self, username: str, password: str, role: str) -> dict:
        if role not in ROLES:
            raise ValueError("Unknown role.")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"The password must be at least {MIN_PASSWORD_LENGTH} characters.")
        if not 3 <= len(username) <= MAX_USERNAME_LENGTH:
            raise ValueError(f"The username must be 3-{MAX_USERNAME_LENGTH} characters.")
        if self.user_by_username(username):
            raise ValueError("That username is taken.")
        user = {"id": uuid.uuid4().hex, "username": username, "role": role}
        with self.store._tx() as c:
            c.execute("INSERT INTO dev_users (id, username, password_hash, role, created_at) VALUES (?,?,?,?,?)", (user["id"], username, hash_password(password), role, time.time()))
        return user

    def user_by_username(self, username: str) -> dict | None:
        return self.store._one("SELECT * FROM dev_users WHERE username = ?", (username,))

    def users(self) -> list[dict]:
        return self.store._all("SELECT id, username, role, active, created_at, (SELECT MAX(created_at) FROM dev_sessions s WHERE s.user_id = dev_users.id) AS last_login FROM dev_users ORDER BY created_at")

    def set_active(self, user_id: str, active: bool) -> None:
        with self.store._tx() as c:
            c.execute("UPDATE dev_users SET active = ? WHERE id = ?", (int(active), user_id))
            if not active:
                c.execute("UPDATE dev_sessions SET revoked = 1 WHERE user_id = ?", (user_id,))

    def admins_active(self) -> int:
        return self.store._one("SELECT COUNT(*) AS n FROM dev_users WHERE role = 'dev_admin' AND active = 1")["n"]

    # ---------- sessions ----------
    def login_failed(self, user_id: str) -> None:
        with self.store._tx() as c:
            c.execute("UPDATE dev_users SET failed_logins = failed_logins + 1, locked_until = CASE WHEN failed_logins + 1 >= ? THEN ? ELSE locked_until END WHERE id = ?",
                      (MAX_FAILED, time.time() + LOCKOUT_S, user_id))

    def create_session(self, user_id: str) -> str:
        token, now = new_token(), time.time()
        with self.store._tx() as c:
            c.execute("UPDATE dev_users SET failed_logins = 0, locked_until = 0 WHERE id = ?", (user_id,))
            c.execute("INSERT INTO dev_sessions VALUES (?,?,?,?,0)", (hash_token(token), user_id, now, now + SESSION_TTL_S))
        return token

    def session_user(self, token: str) -> dict | None:
        return self.store._one(
            "SELECT u.id, u.username, u.role FROM dev_sessions s JOIN dev_users u ON u.id = s.user_id WHERE s.token_hash = ? AND s.revoked = 0 AND s.expires_at > ? AND u.active = 1",
            (hash_token(token), time.time()))

    def revoke(self, token: str) -> None:
        with self.store._tx() as c:
            c.execute("UPDATE dev_sessions SET revoked = 1 WHERE token_hash = ?", (hash_token(token),))

    # ---------- audit ----------
    def audit(self, actor_id: str | None, action: str, target: str | None = None, reason: str | None = None, ip: str | None = None) -> None:
        with self.store._tx() as c:
            c.execute("INSERT INTO dev_audit (actor_id, action, target, reason, ip, created_at) VALUES (?,?,?,?,?,?)", (actor_id, action, (target or "")[:200] or None, (reason or "")[:500] or None, ip, time.time()))

    def audit_entries(self, limit: int = 200) -> list[dict]:
        return self.store._all("SELECT a.id, a.action, a.target, a.reason, a.ip, a.created_at, u.username AS actor FROM dev_audit a LEFT JOIN dev_users u ON u.id = a.actor_id ORDER BY a.id DESC LIMIT ?", (limit,))

    # ---------- runtime settings (override the environment, audited) ----------
    def get_setting(self, key: str) -> str | None:
        row = self.store._one("SELECT value FROM dev_settings WHERE key = ?", (key,))
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self.store._tx() as c:
            c.execute("INSERT OR REPLACE INTO dev_settings VALUES (?,?,?)", (key, value, time.time()))


def error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


def requires_dev(role: str = "dev_viewer"):
    """Role check for portal endpoints. Outside the allowed networks the portal does not exist (404)."""
    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: web.Request):
            if not ip_allowed(request.remote):
                raise web.HTTPNotFound()
            header = request.headers.get("Authorization", "")
            token = header[7:] if header.startswith("Bearer ") else ""
            user = request.app[DEV_AUTH].session_user(token) if token else None
            if user is None:
                return error(401, "Please log in.")
            if RANK[user["role"]] < RANK[role]:
                return error(403, "Your role cannot do that.")
            request[DEV_USER] = {**user, "token": token}
            return await handler(request)
        return wrapper
    return decorator


DEV_AUTH = web.AppKey("dev_auth", DevAuth)


async def login(request: web.Request) -> web.Response:
    auth: DevAuth = request.app[DEV_AUTH]
    if not ip_allowed(request.remote):
        raise web.HTTPNotFound()
    if not await request.app[LIMITER].allow(f"devlogin:{request.remote}", 10, 60):
        return error(429, "Too many attempts. Wait a minute.")
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return error(400, "Body must be a JSON object.")
    username, password = str(body.get("username", ""))[:MAX_USERNAME_LENGTH], str(body.get("password", ""))[:256]
    user = auth.user_by_username(username)
    valid = await asyncio.to_thread(verify_password, password, user["password_hash"] if user else DUMMY_PASSWORD_HASH)
    if user is None:
        return error(401, "Wrong username or password.")
    if user["locked_until"] > time.time():
        return error(423, "Account locked after failed attempts. Try again in 15 minutes.")
    if not valid or not user["active"]:
        auth.login_failed(user["id"])
        auth.audit(user["id"], "login.failed", ip=request.remote)
        return error(401, "Wrong username or password.")
    token = auth.create_session(user["id"])
    auth.audit(user["id"], "login", ip=request.remote)
    return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})


@requires_dev("dev_viewer")
async def logout(request: web.Request) -> web.Response:
    request.app[DEV_AUTH].revoke(request[DEV_USER]["token"])
    return web.json_response({"ok": True})


@requires_dev("dev_viewer")
async def me(request: web.Request) -> web.Response:
    user = request[DEV_USER]
    return web.json_response({"id": user["id"], "username": user["username"], "role": user["role"]})


__all__ = ["DEV_AUTH", "DEV_USER", "DevAuth", "ROLES", "STORE", "enabled", "requires_dev", "login", "logout", "me"]

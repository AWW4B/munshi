"""Accounts belong to the Munshi server. A shop computer never stores a password.

The server's Core database (munshi-core) is where every username and password lives, for shop users and for Munshi's own staff. A shop
computer holds only the shop's own books: its POS data and the tables built on it. So on a shop computer, signing in and signing up are
passed to the server, and the answer decides:

    login   the username and password go to the server over HTTPS; the server alone says yes or no.
    signup  the server creates the account; the shop computer only learns that it exists.

What the shop computer keeps is a *shadow* of the person, so the books can refer to them: their id (the server's own id), their username,
their role and their shop. The shadow's password field holds a marker that can never match a password, so there is nothing to crack and
nothing to keep in step. If the shadow is deleted, the next sign-in recreates it from the server.

The session the person then gets is the shop computer's own (it has to be: the books are here), and it lasts 24 hours, so an account the
server switches off stops working here within a day. The server's own session is ended straight away; it is not needed again.

One shop computer serves one shop. The first person to sign in sets it up for their shop (and registers this computer as the shop's
desktop, so phones can be paired); someone from a different shop is refused.
"""

from __future__ import annotations

import asyncio
import logging
import time

import aiohttp
from aiohttp import web

from .api import CLOUD_AUTH, STORE, TENANT_ROLES, _error, _json_body
from .security import MAX_USERNAME_LENGTH

log = logging.getLogger("munshi.cloudauth")

NOT_A_PASSWORD = "!managed-by-the-munshi-server"      # not in the scrypt format, so verify_password() is False for every input
SESSION_TTL_S = 24 * 3600
GENERIC = "Wrong username or password."
UNREACHABLE = "Munshi could not reach the server. Check this computer's internet connection and try again."


class CloudAuthError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class CloudAuth:
    def __init__(self, base_url: str, session_factory=aiohttp.ClientSession, timeout_s: float = 15):
        self.base_url = base_url.rstrip("/")
        self._session_factory = session_factory
        self._timeout = aiohttp.ClientTimeout(total=timeout_s)
        self.enroll = None           # set by the shop server: registers this computer as the shop's desktop for the first (owner) sign-in

    # ------------------------------------------------------------------ talking to the server
    async def _post(self, path: str, body: dict, token: str | None = None) -> tuple[int, dict]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with self._session_factory(timeout=self._timeout) as session:
                async with session.post(self.base_url + path, json=body, headers=headers) as response:
                    try:
                        data = await response.json(content_type=None)
                    except Exception:  # noqa: BLE001 - a non-JSON reply (a proxy error page) is "unreachable" to a person
                        data = {}
                    return response.status, data if isinstance(data, dict) else {}
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            raise CloudAuthError(503, UNREACHABLE) from None

    async def _end_server_session(self, token: str | None) -> None:
        if token:
            try:
                await self._post("/api/auth/logout", {}, token)
            except CloudAuthError:
                pass                       # it expires by itself

    async def _server_answer(self, path: str, body: dict) -> dict:
        status, data = await self._post(path, body)
        if status >= 400 or not data.get("token"):
            if status in (401, 403, 404):
                raise CloudAuthError(401 if status != 403 else 403, data.get("error") or GENERIC)
            raise CloudAuthError(status if status >= 400 else 502, data.get("error") or UNREACHABLE)
        account = data.get("account")
        role = (data.get("user") or {}).get("role") or data.get("role")
        username = (data.get("user") or {}).get("username") or data.get("username")
        if not account or role not in TENANT_ROLES:      # Munshi's own staff and admins sign in at /admin/, never to a shop
            await self._end_server_session(data["token"])
            raise CloudAuthError(401, GENERIC)
        return {"account": account, "role": role, "username": username, "cloud_token": data["token"]}

    # ------------------------------------------------------------------ the shop computer's shadow of the person
    def _provision(self, store, who: dict) -> dict:
        account = who["account"]
        existing = store._one("SELECT id FROM tenants ORDER BY created_at LIMIT 1")
        if existing and existing["id"] != account["tenant_id"]:
            legacy = store._one("SELECT 1 AS x FROM users WHERE tenant_id = ? AND password_hash != ?", (existing["id"], NOT_A_PASSWORD))
            if legacy:
                raise CloudAuthError(403, "This computer still has a shop from an older version, created here instead of on Munshi. Move that shop aside to start again "
                                          "(scripts/dev-desktop.ps1 -Fresh does it).")
            raise CloudAuthError(403, "This computer is set up for another shop. Sign in with that shop's account, or ask Munshi support to move this computer.")
        now = time.time()
        # (the lookups happen before the write: a transaction holds the store's lock, and a second query inside it would wait for itself)
        shop_known = store._one("SELECT id FROM shops WHERE id = ?", (account["shop_id"],)) is not None
        user_known = store._one("SELECT id FROM users WHERE id = ?", (account["user_id"],)) is not None
        with store._tx() as c:
            if not existing:
                c.execute("INSERT INTO tenants (id, name, plan, monthly_query_quota, status, created_at) VALUES (?,?,?,?,?,?)",
                          (account["tenant_id"], account.get("tenant_name") or account.get("shop_name") or "Shop", "shop-server", 0, "active", now))
            if not shop_known:
                c.execute("INSERT INTO shops (id, tenant_id, name, created_at) VALUES (?,?,?,?)",
                          (account["shop_id"], account["tenant_id"], account.get("shop_name") or "Shop", now))
            if user_known:
                c.execute("UPDATE users SET username = ?, role = ?, active = 1, password_hash = ?, phone = ? WHERE id = ?",
                          (who["username"], who["role"], NOT_A_PASSWORD, account.get("phone"), account["user_id"]))
            else:
                c.execute("INSERT INTO users (id, tenant_id, username, password_hash, role, active, failed_logins, locked_until, created_at, phone) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (account["user_id"], account["tenant_id"], who["username"], NOT_A_PASSWORD, who["role"], 1, 0, 0, now, account.get("phone")))
        user = store._one("SELECT * FROM users WHERE id = ?", (account["user_id"],))
        if who["role"] == "owner" and self.enroll is not None:
            self.enroll(user, store._one("SELECT * FROM shops WHERE id = ?", (account["shop_id"],)), store._one("SELECT * FROM tenants WHERE id = ?", (account["tenant_id"],)))
        return user

    # ------------------------------------------------------------------ the link to the AI proxy, made without anyone typing a code
    async def _link_agent(self, app: web.Application, who: dict) -> None:
        """The first time the shop's owner signs in on this computer, link it to their Munshi account: ask the server for a one-time code
        (with the session the sign-in just opened), trade it for this computer's agent token, and keep that. From then on every model call
        goes through the server's AI proxy with that token. Nobody sees or types anything."""
        if who["role"] != "owner":
            return
        from .hub.pos import LINK            # only a shop computer has a link; imported here so the cloud never needs the agent package

        link = app.get(LINK)
        if link is None or link.linked:
            return
        status, data = await self._post("/api/shop/agent-code", {"shop_id": who["account"]["shop_id"]}, who["cloud_token"])
        code = data.get("code") if status == 200 else None
        if not code:
            log.warning("could not get a link code for this computer (HTTP %s): %s", status, data.get("error"))
            return
        await link.enroll(code, cloud_url=self.base_url)
        log.info("this computer is linked to the Munshi account of %s", who["account"].get("shop_name"))

    # ------------------------------------------------------------------ what the shop computer's own sign-in routes call
    async def user_for(self, request: web.Request, path: str, body: dict) -> tuple[dict, dict]:
        """(the shop computer's user row, the server's answer). Raises CloudAuthError."""
        who = await self._server_answer(path, body)
        return await self._finish(request, who), who

    async def _finish(self, request: web.Request, who: dict) -> dict:
        """Set this computer up for the person, link it if it is not linked yet, and end the server's session: it is not needed again."""
        try:
            user = await asyncio.to_thread(self._provision, request.app[STORE], who)
            try:
                await self._link_agent(request.app, who)
            except Exception:  # noqa: BLE001 - signing in must work even if the link could not be made now; it is tried again at the next sign-in
                log.warning("could not link this computer to the Munshi account", exc_info=True)
            return user
        finally:
            await self._end_server_session(who.get("cloud_token"))

    async def login(self, request: web.Request) -> web.Response:
        body = await _json_body(request)
        payload = {"username": str(body.get("username", ""))[:MAX_USERNAME_LENGTH], "password": str(body.get("password", ""))[:256]}
        try:
            user, _ = await self.user_for(request, "/api/auth/login", payload)
        except CloudAuthError as exc:
            return _error(exc.status, exc.message)
        store = request.app[STORE]
        token = store.create_session(user["id"], SESSION_TTL_S)
        store.audit("login", {"username": user["username"], "via": "munshi-server"}, actor_id=user["id"], tenant_id=user["tenant_id"])
        return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})

    async def signup(self, request: web.Request) -> web.Response:
        body = await _json_body(request)
        payload = {k: body.get(k) for k in ("username", "password", "shop_name", "phone") if body.get(k) is not None}
        try:
            status, data = await self._post("/api/auth/signup", payload)
        except CloudAuthError as exc:
            return _error(exc.status, exc.message)
        if status != 201:
            return _error(status if status >= 400 else 502, data.get("error") or UNREACHABLE)
        try:
            user, who = await self.user_for_new_account(request, data)
        except CloudAuthError as exc:
            return _error(exc.status, exc.message)
        store = request.app[STORE]
        token = store.create_session(user["id"], SESSION_TTL_S)
        store.audit("auth.signup", {"username": user["username"], "via": "munshi-server"}, actor_id=user["id"], tenant_id=user["tenant_id"])
        return web.json_response({"token": token, "username": user["username"], "role": user["role"], "tenant_id": user["tenant_id"],
                                  "shop_id": who["account"]["shop_id"], "shop_name": who["account"].get("shop_name")}, status=201)

    async def user_for_new_account(self, request: web.Request, data: dict) -> tuple[dict, dict]:
        who = {"account": data["account"], "role": data["role"], "username": data["username"], "cloud_token": data.get("token")}
        return await self._finish(request, who), who


def install(app: web.Application, base_url: str, **kwargs) -> CloudAuth:
    auth = CloudAuth(base_url, **kwargs)
    app[CLOUD_AUTH] = auth
    return auth

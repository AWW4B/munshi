"""Device endpoints (docs/product-plan/05). All of them answer on /v1/... and are intended for the `device.` host."""

from __future__ import annotations

import asyncio
import time

from aiohttp import web

from .. import entitlements
from ..api import CLOUD_AUTH, LIMITER, STORE, TOKEN, USER, _json_body, requires
from ..security import DUMMY_PASSWORD_HASH, MAX_USERNAME_LENGTH, verify_password
from .auth import DEVICE, DEVICES, deny, device_route, verify_embedded_key
from .service import DeviceError, DeviceService

OWNER = ("owner",)
TENANT_ROLES = ("owner", "accountant", "salesman", "viewer")


def _fail(exc: DeviceError) -> web.Response:
    return web.json_response({"error": exc.message, "code": exc.code}, status=exc.status)


def _service(request: web.Request) -> DeviceService:
    return request.app[DEVICES]


def _shop(request: web.Request, tenant_id: str, shop_id: str) -> dict | None:
    shop = request.app[STORE].get_shop(shop_id)
    return shop if shop and shop["tenant_id"] == tenant_id else None


def handled(handler):
    async def wrapper(request: web.Request):
        try:
            return await handler(request)
        except DeviceError as exc:
            return _fail(exc)
    wrapper.__name__ = handler.__name__
    for attr in ("device_route", "required_roles"):
        if hasattr(handler, attr):
            setattr(wrapper, attr, getattr(handler, attr))
    return wrapper


# ------------------------------------------------------------------ enrolment
@handled
async def enroll(request: web.Request) -> web.Response:
    """The owner, signed in with a normal session, registers THIS computer's key as the shop's desktop."""
    if not await request.app[LIMITER].allow(f"enroll-device:{request.remote}", 10, 600):
        return deny(429, "rate_limited", "Too many attempts. Wait a few minutes.")
    bearer = request.headers.get("Authorization", "")
    token = bearer[7:] if bearer.startswith("Bearer ") else ""
    user = request.app[STORE].session_user(token) if token else None
    if user is None or user["role"] not in OWNER or not user["tenant_id"]:
        return deny(401, "unauthorised", "Sign in as the shop owner first.")
    jwk, failure = await verify_embedded_key(request)
    if failure:
        return failure
    body = await _json_body(request)
    if body.get("jwk") != jwk:
        return deny(400, "bad_key", "The proof must be signed by the key being registered.")
    shop = _pick_shop(request, user, body.get("shop_id"))
    if shop is None:
        return deny(404, "not_found", "Shop not found.")
    device = _service(request).enroll_desktop(user=user, shop=shop, jwk=jwk, label=body.get("label", "Shop computer"), platform=body.get("platform", ""),
                                              app_version=body.get("app_version", ""), key_protection=body.get("key_protection", "unverified"), replace=body.get("replace") is True)
    return web.json_response(device, status=201)


def _pick_shop(request: web.Request, user: dict, shop_id) -> dict | None:
    shops = request.app[STORE].shops_for_tenant(user["tenant_id"])
    return next((s for s in shops if not shop_id or s["id"] == shop_id), None)


# ------------------------------------------------------------------ user sessions on a device
@device_route()
@handled
async def device_login(request: web.Request) -> web.Response:
    store, device = request.app[STORE], request[DEVICE]
    if not await request.app[LIMITER].allow(f"device-login:{device['id']}", 10, 60) or not await request.app[LIMITER].allow(f"login:{request.remote}", 10, 60):
        return deny(429, "rate_limited", "Too many attempts. Wait a minute.")
    body = await _json_body(request)
    username, password = str(body.get("username", ""))[:MAX_USERNAME_LENGTH], str(body.get("password", ""))[:256]
    if (auth := request.app.get(CLOUD_AUTH)) is not None:           # the Munshi server decides; this computer keeps no password
        from ..cloudauth import CloudAuthError

        try:
            user, _ = await auth.user_for(request, "/api/auth/login", {"username": username, "password": password})
        except CloudAuthError as exc:
            return deny(exc.status, "bad_credentials" if exc.status == 401 else "sign_in_failed", exc.message)
        if user["tenant_id"] != device["tenant_id"]:                # right password, wrong shop: indistinguishable from a wrong password
            return deny(401, "bad_credentials", "Wrong username or password.")
        token = _service(request).create_session(user["id"], device)
        store.audit("login", {"username": user["username"], "device_id": device["id"], "via": "munshi-server"}, actor_id=user["id"], tenant_id=user["tenant_id"])
        return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})
    user = store.user_by_username(username)
    valid = await asyncio.to_thread(verify_password, password, user["password_hash"] if user else DUMMY_PASSWORD_HASH)
    if user is None:
        return deny(401, "bad_credentials", "Wrong username or password.")
    if user["locked_until"] > time.time():
        return deny(423, "locked", "Account locked after failed attempts. Try again in 15 minutes.")
    if not valid or not user["active"]:
        store.record_login_failure(user["id"])
        return deny(401, "bad_credentials", "Wrong username or password.")
    if user["tenant_id"] != device["tenant_id"]:                  # right password, wrong shop: indistinguishable from a wrong password
        store.record_login_failure(user["id"])
        return deny(401, "bad_credentials", "Wrong username or password.")
    token = _service(request).create_session(user["id"], device)
    store.audit("login", {"username": user["username"], "device_id": device["id"]}, actor_id=user["id"], tenant_id=user["tenant_id"])
    return web.json_response({"token": token, "user": {"username": user["username"], "role": user["role"]}})


@device_route(roles=TENANT_ROLES)
async def device_logout(request: web.Request) -> web.Response:
    request.app[STORE].revoke_session(request[TOKEN])
    return web.json_response({"ok": True})


@device_route()
async def me(request: web.Request) -> web.Response:
    device = request[DEVICE]
    return web.json_response({**_service(request).public(device), "shop_id": device["shop_id"]})


# ------------------------------------------------------------------ pairing
@device_route(roles=OWNER, kinds=("desktop",))
@handled
async def pairing_start(request: web.Request) -> web.Response:
    body = await _json_body(request)
    return web.json_response(_service(request).start_pairing(desktop=request[DEVICE], user=request[USER], label=body.get("label", "")), status=201)


@handled
async def pairing_claim(request: web.Request) -> web.Response:
    """The phone, before it has any identity. It proves it holds the key it is registering; the code proves nothing on its own."""
    limiter = request.app[LIMITER]
    if not await limiter.allow(f"pair-claim:{request.remote}", 20, 3600):
        return deny(429, "rate_limited", "Too many attempts. Try again later.")
    jwk, failure = await verify_embedded_key(request)
    if failure:
        return failure
    body = await _json_body(request)
    pairing_id = str(body.get("pairing_id", ""))[:40]
    if not pairing_id:          # typed by hand on the phone: the code alone finds the shop's one open pairing
        pairing_id = _service(request).open_pairing_for_code(str(body.get("code", ""))[:20]) or ""
    if body.get("jwk") != jwk or not await limiter.allow(f"pair-claim-id:{pairing_id}", 12, 600):
        return deny(400, "pairing_invalid", "That pairing code is not valid. Ask for a new one on the computer.")
    result = _service(request).claim_pairing(pairing_id=pairing_id, code=str(body.get("code", ""))[:20], jwk=jwk, platform=body.get("platform", ""),
                                             app_version=body.get("app_version", ""), key_protection=body.get("key_protection", "unverified"))
    return web.json_response(result, status=201)


@device_route(allow_pending=True)
@handled
async def pairing_status(request: web.Request) -> web.Response:
    return web.json_response(_service(request).pairing_status(request.match_info["pairing_id"], request[DEVICE]))


@device_route(roles=OWNER, kinds=("desktop",))
async def pairing_pending(request: web.Request) -> web.Response:
    return web.json_response({"items": _service(request).pending_for_shop(request[DEVICE]["shop_id"])})


@device_route(roles=OWNER, kinds=("desktop",))
@handled
async def pairing_decision(request: web.Request) -> web.Response:
    body = await _json_body(request)
    if type(body.get("approve")) is not bool:
        return deny(400, "bad_request", "Say approve: true or false.")
    return web.json_response(_service(request).decide_pairing(pairing_id=request.match_info["pairing_id"], desktop=request[DEVICE], user=request[USER], approve=body["approve"]))


# ------------------------------------------------------------------ managing devices (the shop owner)
@device_route(roles=OWNER)
async def list_devices(request: web.Request) -> web.Response:
    device = request[DEVICE]
    return web.json_response({"items": _service(request).list_devices(device["shop_id"]), "this_device": device["id"]})


def _manage(status: str):
    @device_route(roles=OWNER)
    @handled
    async def handler(request: web.Request) -> web.Response:
        service, caller = _service(request), request[DEVICE]
        target = service.device(request.match_info["device_id"], caller["tenant_id"])
        if target is None or target["shop_id"] != caller["shop_id"]:
            return deny(404, "not_found", "Device not found.")
        if target["id"] == caller["id"]:
            return deny(409, "self", "A device cannot change its own status. Use another device.")
        if target["kind"] == "desktop":      # a stolen unlocked phone must not be able to cut the shop off: the computer is replaced by enrolling a new one
            return deny(403, "desktop_protected", "The shop computer cannot be removed from a phone. Enrol the new computer, or ask Munshi support.")
        body = await _json_body(request)
        return web.json_response(service.set_status(target, status, request[USER]["id"], str(body.get("reason", ""))))
    handler.__name__ = f"device_{status}"
    return handler


# ------------------------------------------------------------------ Munshi operators
def _staff_manage(status: str):
    @requires("staff", "admin")
    @handled
    async def handler(request: web.Request) -> web.Response:
        service = _service(request)
        target = service.device(request.match_info["device_id"])
        if target is None:
            return deny(404, "not_found", "Device not found.")
        body = await _json_body(request)
        return web.json_response(service.set_status(target, status, request[USER]["id"], "operator: " + str(body.get("reason", ""))))
    handler.__name__ = f"staff_device_{status}"
    return handler


@requires("staff", "admin")
async def staff_devices(request: web.Request) -> web.Response:
    tenant_id = request.match_info["tenant_id"]
    rows = request.app[STORE]._all("SELECT * FROM devices WHERE tenant_id = ? ORDER BY created_at", (tenant_id,))
    return web.json_response({"items": [_service(request).public(r) | {"shop_id": r["shop_id"]} for r in rows]})


@requires("staff", "admin")
async def staff_entitlements(request: web.Request) -> web.Response:
    store, tenant_id = request.app[STORE], request.match_info["tenant_id"]
    if store.get_tenant(tenant_id) is None:
        return deny(404, "not_found", "Tenant not found.")
    return web.json_response({"effective": entitlements.resolve(store, tenant_id), "overrides": entitlements.list_overrides(store, tenant_id), "features": list(entitlements.FEATURES), "limits": list(entitlements.DEFAULT_LIMITS)})


@requires("staff", "admin")
@handled
async def staff_set_entitlement(request: web.Request) -> web.Response:
    store, tenant_id = request.app[STORE], request.match_info["tenant_id"]
    if store.get_tenant(tenant_id) is None:
        return deny(404, "not_found", "Tenant not found.")
    body = await _json_body(request)
    try:
        row = entitlements.set_override(store, tenant_id=tenant_id, feature=str(body.get("feature", "")), effect=str(body.get("effect", "")), reason=str(body.get("reason", "")),
                                        set_by=request[USER]["id"], shop_id=body.get("shop_id"), device_id=body.get("device_id"), limit_value=body.get("limit_value"),
                                        ends_at=body.get("ends_at"))
    except entitlements.EntitlementError as exc:
        return deny(400, "bad_request", str(exc))
    return web.json_response(row, status=201)


@requires("staff", "admin")
async def staff_clear_entitlement(request: web.Request) -> web.Response:
    cleared = entitlements.clear_override(request.app[STORE], request.match_info["override_id"], request.match_info["tenant_id"], request[USER]["id"])
    return web.json_response({"ok": True}) if cleared else deny(404, "not_found", "Override not found.")


@device_route(roles=TENANT_ROLES)
async def my_entitlements(request: web.Request) -> web.Response:
    device = request[DEVICE]
    return web.json_response(entitlements.resolve(request.app[STORE], device["tenant_id"], device["shop_id"], device["id"]))


def add_device_routes(app: web.Application, service: DeviceService) -> None:
    app[DEVICES] = service
    r = app.router
    r.add_post("/v1/devices/enroll", enroll)
    r.add_get("/v1/devices/me", me)
    r.add_get("/v1/devices", list_devices)
    r.add_post("/v1/devices/{device_id}/revoke", _manage("revoked"))
    r.add_post("/v1/devices/{device_id}/suspend", _manage("suspended"))
    r.add_post("/v1/devices/{device_id}/resume", _manage("active"))
    r.add_post("/v1/auth/session", device_login)
    r.add_post("/v1/auth/logout", device_logout)
    r.add_post("/v1/pairing/start", pairing_start)
    r.add_post("/v1/pairing/claim", pairing_claim)
    r.add_get("/v1/pairing/pending", pairing_pending)
    r.add_get("/v1/pairing/{pairing_id}", pairing_status)
    r.add_post("/v1/pairing/{pairing_id}/decision", pairing_decision)
    r.add_get("/v1/entitlements", my_entitlements)
    r.add_get("/api/admin/tenants/{tenant_id}/devices", staff_devices)
    r.add_post("/api/admin/devices/{device_id}/revoke", _staff_manage("revoked"))
    r.add_post("/api/admin/devices/{device_id}/suspend", _staff_manage("suspended"))
    r.add_post("/api/admin/devices/{device_id}/resume", _staff_manage("active"))
    r.add_get("/api/admin/tenants/{tenant_id}/entitlements", staff_entitlements)
    r.add_post("/api/admin/tenants/{tenant_id}/entitlements", staff_set_entitlement)
    r.add_post("/api/admin/tenants/{tenant_id}/entitlements/{override_id}/delete", staff_clear_entitlement)

"""Per-request device proof (docs/product-plan/05 section 1).

Every device request carries `Munshi-Proof`, a compact ES256 JWS signed by the device's private key with claims:
  htm  HTTP method                htu  request path and query         iat  issue time (within +-60 s of the server clock)
  jti  unique id, accepted once   bh   SHA-256 of the request body    ath  SHA-256 of the bearer token, when there is one
The header carries `kid` = the key's thumbprint (the server looks the key up; it never trusts a key sent with the request),
except on first enrolment and pairing claims, where the device has no record yet and sends its public key as `jwk` to prove
possession of it.

A proof is useless on any other request (method, path, body and token are signed), after a minute, or twice.
"""

from __future__ import annotations

import json
import time
from functools import wraps

from aiohttp import web

from ..api import STORE, TOKEN, USER
from . import jose
from .service import PROOF_WINDOW_S, DeviceService

DEVICES = web.AppKey("devices", DeviceService)
DEVICE = web.RequestKey("device", dict)
PROOF_CLAIMS = web.RequestKey("proof_claims", dict)


def deny(status: int, code: str, message: str) -> web.Response:
    return web.json_response({"error": message, "code": code}, status=status)


async def _verify(request: web.Request, public_key, claims: dict, signing_input: bytes, signature: bytes) -> tuple[bool, web.Response | None]:
    try:
        jose.verify(public_key, signing_input, signature)
    except jose.JoseError:
        return False, deny(401, "proof_invalid", "The request could not be verified.")
    body = await request.read()
    bearer = request.headers.get("Authorization", "")
    token = bearer[7:] if bearer.startswith("Bearer ") else ""
    problems = []
    if claims.get("htm") != request.method or claims.get("htu") != request.path_qs:
        problems.append("request")
    iat = claims.get("iat")
    if not isinstance(iat, (int, float)) or isinstance(iat, bool) or abs(time.time() - iat) > PROOF_WINDOW_S:
        problems.append("time")
    if claims.get("bh") != jose.body_hash(body):
        problems.append("body")
    if token and claims.get("ath") != jose.body_hash(token.encode()):
        problems.append("token")
    jti = claims.get("jti")
    if not isinstance(jti, str) or not 16 <= len(jti) <= 64:
        problems.append("id")
    if problems:
        return False, deny(401, "proof_invalid", "The request could not be verified.")      # one message: do not tell an attacker which check failed
    if not await request.app[DEVICES].replay.first_use(jti):
        return False, deny(401, "replay", "The request could not be verified.")
    return True, None


def device_route(*, roles: tuple[str, ...] | None = None, kinds: tuple[str, ...] | None = None, allow_pending: bool = False):
    """Authenticate the calling device; with `roles`, also authenticate the user bound to it. Handlers then find request[DEVICE]
    and (with roles) request[USER]."""
    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: web.Request):
            service = request.app[DEVICES]
            try:
                header, claims, signing_input, signature = jose.parse(request.headers.get("Munshi-Proof", ""))
            except jose.JoseError:
                return deny(401, "proof_missing", "This request needs a device proof.")
            device = service.by_thumbprint(str(header.get("kid", "")))
            if device is None:
                return deny(401, "device_unknown", "This device is not registered.")
            ok, failure = await _verify(request, jose.key_from_jwk(json.loads(device["public_jwk"])), claims, signing_input, signature)
            if not ok:
                service.event("proof.rejected", device, {"code": json.loads(failure.body)["code"], "path": request.path})
                return failure
            tenant = request.app[STORE].get_tenant(device["tenant_id"])
            if device["status"] == "revoked" or not tenant or tenant["status"] != "active":
                return deny(401, "device_revoked", "This device has been removed. Please sign in again on a trusted device.")
            if device["status"] == "suspended":
                return deny(401, "device_suspended", "This device is paused. Ask the shop owner or Munshi support.")
            if device["status"] == "pending" and not allow_pending:
                return deny(401, "device_pending", "This device is waiting for approval.")
            if kinds and device["kind"] not in kinds:
                return deny(403, "wrong_device", "This action is not available from this device.")
            request[DEVICE] = device
            if roles is not None:
                bearer = request.headers.get("Authorization", "")
                token = bearer[7:] if bearer.startswith("Bearer ") else ""
                user = service.session_user(token, device)
                if user is None:
                    return deny(401, "user_session_expired", "Please sign in again.")
                if user["role"] not in roles:
                    return deny(403, "forbidden", "Not allowed.")
                request[USER], request[TOKEN] = user, token
            service.touch(device)
            return await handler(request)
        wrapper.device_route = True
        wrapper.required_roles = roles or ()
        return wrapper
    return decorator


async def verify_embedded_key(request: web.Request) -> tuple[dict | None, web.Response | None]:
    """For enrolment and pairing claims: the proof's own `jwk` header is the public key being registered. Returns (jwk, error)."""
    try:
        header, claims, signing_input, signature = jose.parse(request.headers.get("Munshi-Proof", ""))
        jwk = header.get("jwk")
        public_key = jose.key_from_jwk(jwk)
    except jose.JoseError:
        return None, deny(401, "proof_missing", "This request needs a proof from the new device key.")
    ok, failure = await _verify(request, public_key, claims, signing_input, signature)
    return (jwk, None) if ok else (None, failure)

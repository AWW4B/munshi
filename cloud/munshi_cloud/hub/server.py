"""The shop server that Munshi Desktop runs (docs/DESKTOP_HUB.md).

One business, one computer, many phones. The desktop app starts this process; it serves the same Munshi service as the cloud
(same code, same rules), with its database in the app's own folder, on two listeners:

  127.0.0.1:<random>   plain HTTP, for the desktop's own window and the device-management page. Nothing else on the network can reach it.
                       /local/* (device management) additionally needs the per-start secret only the desktop shell knows, or the signed-in owner's session.
  0.0.0.0:<lan port>   HTTPS for the shop's phones on the same Wi-Fi. Every request must come from a private network address, and
                       everything except the pairing steps needs a client certificate this server issued to an approved phone that is
                       still active. Staff pages, the operator API, the agent link and /local/* are not served here at all.

The process prints one JSON line on standard output for the shell ({"local_port", "lan_port", "secret", ...}) and stops when its
standard input closes, like the shop-database service in agent/munshi_agent/localdb.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import json
import secrets
import socket
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from aiohttp import web
from cryptography.hazmat.primitives.asymmetric import ec

from .. import entitlements, incidents
from ..api import CLOUD_AUTH, STORE, _json_body
from ..devices import jose
from ..devices.auth import DEVICE, DEVICES, deny, device_route
from ..devices.service import DeviceError
from ..security import MIN_PASSWORD_LENGTH, hash_password
from ..records import RECORDS, open_shop_records
from ..sync import EVENTS
from .tls import HubTls, check_code, fingerprint

HUB = web.AppKey("hub_state", object)
DEFAULT_LAN_PORT = 47843
DISCOVERY_PORT = 47844
VERSION = "1"
ONLINE_WINDOW_S = 90
TAURI_ORIGINS = {"http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"}

CERT_SCHEMA = """
CREATE TABLE IF NOT EXISTS hub_device_certs (
    device_id TEXT PRIMARY KEY REFERENCES devices(id), cert_sha256 TEXT NOT NULL UNIQUE, cert_pem TEXT NOT NULL, issued_at REAL NOT NULL);
"""

# What a paired phone may reach on the Wi-Fi listener. Anything else answers 404 there, whoever asks.
_LAN_PREFIXES = ("/app/", "/common/", "/api/")
_LAN_BLOCKED = ("/api/admin/", "/api/agent/", "/api/pos/", "/api/support", "/api/data/delete")   # /api/pos/: set-up is desktop only
# What a phone may reach before it holds a certificate (each is protected by its own proof; see devices/auth.py).
_PAIRING_PATHS = ("/v1/pairing/claim", "/v1/hub/hello", "/v1/hub/certificate")


@dataclass
class HubState:
    directory: Path
    hub_id: str
    tls: HubTls
    secret: str
    lan_port: int = 0
    lan_listening: bool = False
    lan_error: str = ""
    started_at: float = field(default_factory=time.time)
    records_problem: str = ""
    recovery_key: str | None = None          # shown once on the desktop, then forgotten (it is never written to disk)

    @classmethod
    def load(cls, directory: Path, secret: str | None = None) -> "HubState":
        directory.mkdir(parents=True, exist_ok=True)
        info_path = directory / "hub.json"
        info = json.loads(info_path.read_text()) if info_path.exists() else {}
        if not info.get("hub_id"):
            info = {"hub_id": "hub_" + uuid.uuid4().hex[:12], "created_at": time.time(), **info}
            info_path.write_text(json.dumps(info, indent=2))
        tls = HubTls(directory / "tls", info["hub_id"])
        tls.ensure()
        return cls(directory=directory, hub_id=info["hub_id"], tls=tls, secret=secret or secrets.token_urlsafe(32),
                   lan_port=int(info.get("lan_port") or DEFAULT_LAN_PORT))

    def remember_port(self, port: int) -> None:
        path = self.directory / "hub.json"
        info = json.loads(path.read_text())
        info["lan_port"] = port
        path.write_text(json.dumps(info, indent=2))
        self.lan_port = port


# ------------------------------------------------------------------ helpers
def lan_addresses() -> list[str]:
    """This computer's private IPv4 addresses, the one with the default route first. Nothing is sent: connecting a UDP socket only
    asks the operating system which interface it would use."""
    found: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    out = []
    for address in found:
        ip = ipaddress.ip_address(address)
        if ip.is_private and not ip.is_loopback and not ip.is_link_local and address not in out:
            out.append(address)
    return out


def private_peer(remote: str | None) -> bool:
    """Only devices on the shop's own network may talk to the Wi-Fi listener. A public address means the port was forwarded
    from the internet (by a router rule or UPnP): refused, whatever else the request carries."""
    try:
        ip = ipaddress.ip_address((remote or "").split("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _loopback(remote: str | None) -> bool:
    try:
        return ipaddress.ip_address((remote or "").split("%")[0]).is_loopback
    except ValueError:
        return False


def _peer_cert(request: web.Request) -> bytes | None:
    transport = request.transport
    ssl_object = transport.get_extra_info("ssl_object") if transport else None
    return ssl_object.getpeercert(binary_form=True) if ssl_object else None


def _on_lan(request: web.Request) -> bool:
    transport = request.transport
    return bool(transport and transport.get_extra_info("ssl_object") is not None)


def _business(store, tenant_id: str | None = None) -> dict | None:
    tenant = store._one("SELECT * FROM tenants WHERE id = ?", (tenant_id,)) if tenant_id else store._one("SELECT * FROM tenants ORDER BY created_at LIMIT 1")
    if tenant is None:
        return None
    shop = store._one("SELECT * FROM shops WHERE tenant_id = ? ORDER BY created_at LIMIT 1", (tenant["id"],))
    owner = store._one("SELECT * FROM users WHERE tenant_id = ? AND role = 'owner' AND active = 1 ORDER BY created_at LIMIT 1", (tenant["id"],))
    desktop = store._one("SELECT * FROM devices WHERE shop_id = ? AND kind = 'desktop' AND status = 'active'", (shop["id"],)) if shop else None
    return {"tenant": tenant, "shop": shop, "owner": owner, "desktop": desktop}


def _html(status: int, message: str) -> web.Response:
    page = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Munshi</title><body style='font-family:sans-serif;padding:24px'><h1>Munshi</h1><p>{message}</p>"
    return web.Response(status=status, text=page, content_type="text/html")


def _refuse(request: web.Request, status: int, code: str, message: str) -> web.Response:
    return deny(status, code, message) if request.path.startswith(("/api/", "/v1/")) else _html(status, message)


# ------------------------------------------------------------------ the guard in front of everything
@web.middleware
async def guard(request: web.Request, handler):
    if not _on_lan(request):
        # The local listener is bound to 127.0.0.1; this is a second lock in case it is ever bound elsewhere by mistake.
        if not _loopback(request.remote):
            return deny(403, "local_only", "This address only answers on the shop computer.")
        return await handler(request)
    return await _lan(request, handler)


async def _lan(request: web.Request, handler):
    if not private_peer(request.remote):
        return _refuse(request, 403, "not_local_network", "Munshi only answers phones on the shop's own Wi-Fi.")
    path = request.path
    der = _peer_cert(request)
    store = request.app[STORE]
    if path in _PAIRING_PATHS or path.startswith("/v1/pairing/"):
        if path.startswith("/v1/pairing/") and path != "/v1/pairing/claim" and request.method != "GET":
            return deny(404, "not_found", "Not found.")
        return await handler(request)
    allowed = (path == "/app" or path.startswith(_LAN_PREFIXES)) and not path.startswith(_LAN_BLOCKED)
    if not allowed:
        return _refuse(request, 404, "not_found", "Not found.")
    if der is None:
        return _refuse(request, 401, "device_unpaired", "This phone is not connected to the shop yet. Open the Munshi app and pair it with the shop computer.")
    row = store._one("SELECT d.* FROM hub_device_certs c JOIN devices d ON d.id = c.device_id WHERE c.cert_sha256 = ?", (fingerprint(der),))
    if row is None or row["status"] == "revoked":
        return _refuse(request, 401, "device_revoked", "This phone was removed from the shop. Ask the owner to connect it again.")
    if row["status"] != "active":
        return _refuse(request, 401, "device_suspended", "This phone is paused. Ask the shop owner.")
    request[DEVICE] = row
    request.app[DEVICES].touch(row)
    if path.startswith("/api/"):
        if path == "/api/auth/login":
            return await _bound_login(request, handler, row)
        bearer = request.headers.get("Authorization", "")
        token = bearer[7:] if bearer.startswith("Bearer ") else ""
        if token and request.app[DEVICES].session_user(token, row) is None:
            return deny(401, "user_session_expired", "Please log in.")     # a session from another device (or another browser) does not work here
    return await handler(request)


async def _bound_login(request: web.Request, handler, device: dict) -> web.StreamResponse:
    """The normal sign-in, then the new session is tied to this phone: it stops working the moment the phone is revoked, and it is
    useless anywhere else even if copied."""
    response = await handler(request)
    if response.status != 200:
        return response
    data = json.loads(response.body)
    token = data.get("token", "")
    user = request.app[STORE].session_user(token)
    if user is None or user["tenant_id"] != device["tenant_id"]:
        request.app[STORE].revoke_session(token)
        return deny(401, "bad_credentials", "Wrong username or password.")
    request.app[DEVICES].bind_session(token, device)
    return response


# ------------------------------------------------------------------ Wi-Fi endpoints for phones
async def hello(request: web.Request) -> web.Response:
    """Lets a phone confirm it reached ITS shop computer (after checking the pinned certificate). The business name is given
    only to a phone that already holds a certificate from this computer."""
    state: HubState = request.app[HUB]
    out = {"app": "munshi-hub", "hub_id": state.hub_id, "version": VERSION, "paired": False}
    der = _peer_cert(request)
    if der:
        row = request.app[STORE]._one("SELECT d.status, d.tenant_id FROM hub_device_certs c JOIN devices d ON d.id = c.device_id WHERE c.cert_sha256 = ?", (fingerprint(der),))
        if row:
            business = _business(request.app[STORE], row["tenant_id"])
            out.update(paired=row["status"] == "active", device_status=row["status"], business=business["tenant"]["name"] if business else "")
    return web.json_response(out)


@device_route(kinds=("mobile",))
async def certificate(request: web.Request) -> web.Response:
    """An approved phone collects its client certificate. The request is signed by the phone's key (devices/auth.py), and the
    certificate is made for exactly that key, so it is useless to anyone who does not hold it."""
    device, store, state = request[DEVICE], request.app[STORE], request.app[HUB]
    row = store._one("SELECT * FROM hub_device_certs WHERE device_id = ?", (device["id"],))
    if row is None:
        public_key = jose.key_from_jwk(json.loads(device["public_jwk"]))
        pem, fp = state.tls.issue_client_cert(public_key, device["id"])
        with store._tx() as c:
            c.execute("INSERT INTO hub_device_certs (device_id, cert_sha256, cert_pem, issued_at) VALUES (?,?,?,?)", (device["id"], fp, pem, time.time()))
        request.app[DEVICES].event("hub.certificate", device)
        row = {"cert_pem": pem}
    business = _business(store, device["tenant_id"])
    return web.json_response({"certificate": row["cert_pem"], "ca": state.tls.ca_pem(), "hub_id": state.hub_id, "device_id": device["id"],
                              "business": business["tenant"]["name"] if business else ""})


# ------------------------------------------------------------------ /local: the desktop's device management
def _local_only(handler):
    async def wrapper(request: web.Request):
        if _on_lan(request):
            return deny(404, "not_found", "Not found.")
        supplied = request.headers.get("Authorization", "")
        if not secrets.compare_digest(supplied, "Bearer " + request.app[HUB].secret):
            # The signed-in owner of this shop may also manage phones from the app window (the local listener only, checked above).
            user = request.app[STORE].session_user(supplied[7:]) if supplied.startswith("Bearer ") else None
            if user is None or user["role"] != "owner":
                return deny(401, "unauthorised", "Not authorised.")
        try:
            return await handler(request)
        except DeviceError as exc:
            return deny(exc.status, exc.code, exc.message)
    wrapper.__name__ = handler.__name__
    wrapper.required_roles = ("shop-computer", "owner")        # route inventory: the desktop shell (per-start secret) or the signed-in owner
    return wrapper


@web.middleware
async def local_cors(request: web.Request, handler):
    """The device-management page ships inside the desktop app (origin tauri.localhost) and calls /local/* here."""
    if not request.path.startswith("/local/"):
        return await handler(request)
    origin = request.headers.get("Origin", "")
    if request.method == "OPTIONS":
        response = web.Response(status=204)
    else:
        response = await handler(request)
    if origin in TAURI_ORIGINS and not _on_lan(request):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST"
        response.headers["Vary"] = "Origin"
    return response


def _status_payload(request: web.Request) -> dict:
    state: HubState = request.app[HUB]
    store = request.app[STORE]
    business = _business(store)
    fp = state.tls.server_fingerprint()
    connected = request.app[EVENTS].connected_devices() if EVENTS in request.app else set()
    records = request.app.get(RECORDS)
    out = {"hub_id": state.hub_id, "setup_done": bool(business and business["owner"] and business["desktop"]), "started_at": state.started_at,
           "records": {"available": records is not None, "encryption": records.db.encryption if records else None, "problem": state.records_problem,
                       "recovery_key": state.recovery_key},
           "lan": {"listening": state.lan_listening, "error": state.lan_error, "port": state.lan_port, "addresses": lan_addresses(),
                   "fingerprint": fp, "check_code": check_code(fp)}}
    if business:
        out["business"] = business["tenant"]["name"]
        out["owner"] = business["owner"]["username"] if business["owner"] else None
        devices = store._all("SELECT status FROM devices WHERE tenant_id = ? AND kind = 'mobile'", (business["tenant"]["id"],))
        out["phones"] = {"active": sum(1 for d in devices if d["status"] == "active"), "pending": sum(1 for d in devices if d["status"] == "pending"),
                         "connected": len(connected)}
    return out


@_local_only
async def local_status(request: web.Request) -> web.Response:
    return web.json_response(_status_payload(request))


@_local_only
async def local_recovery_seen(request: web.Request) -> web.Response:
    """The owner wrote the shop database's recovery key down: forget it."""
    request.app[HUB].recovery_key = None
    return web.json_response({"ok": True})


def enroll_this_computer(app: web.Application, owner: dict, shop: dict, tenant: dict) -> None:
    """Register this computer as the shop's desktop, once, so phones can be paired with it. Safe to call on every owner sign-in."""
    store = app[STORE]
    if store._one("SELECT id FROM devices WHERE shop_id = ? AND kind = 'desktop' AND status IN ('pending','active','suspended')", (shop["id"],)):
        return
    # This computer IS the server, so it is registered with a key made here; requests from it arrive over 127.0.0.1, not with proofs.
    key = ec.generate_private_key(ec.SECP256R1())
    app[DEVICES].enroll_desktop(user=owner, shop=shop, jwk=jose.public_jwk(key.public_key()), label=socket.gethostname()[:60] or "Shop computer",
                                platform="windows", app_version=VERSION, key_protection="software")
    # The shop runs its own server: the number of phones is limited by the shop, not by a cloud plan.
    entitlements.set_override(store, tenant_id=tenant["id"], feature="limit:max_mobile_devices", effect="allow", reason="the shop runs its own server", set_by=owner["id"], limit_value=10_000)
    store.audit("hub.setup", {"business": tenant["name"]}, actor_id=owner["id"], tenant_id=tenant["id"])


@_local_only
async def local_setup(request: web.Request) -> web.Response:
    """First run, development only: the business, its owner account, and this computer as the shop's desktop. Only while nothing is set up.
    With the Munshi server configured (--auth-url) accounts are created there, never here, so this is refused."""
    if CLOUD_AUTH in request.app:
        return deny(410, "accounts_are_on_the_server", "Accounts are created on Munshi, not on this computer. Create an account or log in.")
    store = request.app[STORE]
    if _business(store):
        return deny(409, "already_set_up", "This computer is already set up.")
    body = await _json_body(request)
    name = str(body.get("business", "")).strip()[:80]
    username = str(body.get("username", "")).strip()[:40]
    password = str(body.get("password", ""))
    if not name or not username:
        return deny(400, "bad_request", "Enter the business name and the owner's username.")
    if len(password) < MIN_PASSWORD_LENGTH:
        return deny(400, "weak_password", f"The password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if store.user_by_username(username):
        return deny(409, "username_taken", "That username is taken. Choose another.")
    tenant = store.create_tenant(name)
    shop = store.create_shop(tenant["id"], name)
    owner = store.create_user(tenant["id"], username, await asyncio.to_thread(hash_password, password), "owner")
    owner = store._one("SELECT * FROM users WHERE id = ?", (owner["id"],))
    enroll_this_computer(request.app, owner, shop, tenant)
    return web.json_response(_status_payload(request), status=201)


def _require_business(request: web.Request) -> dict:
    business = _business(request.app[STORE])
    if not business or not business["desktop"] or not business["owner"]:
        raise DeviceError(409, "not_set_up", "Finish setting up this computer first.")
    return business


@_local_only
async def local_pairing_start(request: web.Request) -> web.Response:
    business = _require_business(request)
    state: HubState = request.app[HUB]
    if not state.lan_listening:
        return deny(409, "lan_off", "Phones cannot connect: the Wi-Fi connection is not running. " + state.lan_error)
    body = await _json_body(request)
    label = str(body.get("label", "")).strip()[:60] or "Phone"
    started = request.app[DEVICES].start_pairing(desktop=business["desktop"], user=business["owner"], label=label)
    addresses = lan_addresses()
    fp = state.tls.server_fingerprint()
    qr = {"t": "munshi-pair", "v": 1, "h": state.hub_id, "a": [f"{a}:{state.lan_port}" for a in addresses], "f": fp, "p": started["pairing_id"],
          "c": started["code"], "n": business["tenant"]["name"][:40]}
    return web.json_response({**started, "label": label, "addresses": addresses, "port": state.lan_port, "check_code": check_code(fp),
                              "qr": json.dumps(qr, separators=(",", ":"))}, status=201)


@_local_only
async def local_pairing_pending(request: web.Request) -> web.Response:
    business = _require_business(request)
    return web.json_response({"items": request.app[DEVICES].pending_for_shop(business["shop"]["id"])})


@_local_only
async def local_pairing_decision(request: web.Request) -> web.Response:
    business = _require_business(request)
    body = await _json_body(request)
    if type(body.get("approve")) is not bool:
        return deny(400, "bad_request", "Say approve: true or false.")
    return web.json_response(request.app[DEVICES].decide_pairing(pairing_id=request.match_info["pairing_id"], desktop=business["desktop"],
                                                                 user=business["owner"], approve=body["approve"]))


@_local_only
async def local_devices(request: web.Request) -> web.Response:
    business = _require_business(request)
    store = request.app[STORE]
    connected = request.app[EVENTS].connected_devices() if EVENTS in request.app else set()
    now = time.time()
    certs = {r["device_id"] for r in store._all("SELECT device_id FROM hub_device_certs")}
    items = []
    for device in request.app[DEVICES].list_devices(business["shop"]["id"]):
        if device["kind"] == "desktop" and device["status"] == "revoked":
            continue
        live = device["id"] in connected
        recent = bool(device["last_seen_at"] and now - device["last_seen_at"] < ONLINE_WINDOW_S)
        items.append({**device, "connected": live, "online": live or recent, "has_certificate": device["id"] in certs,
                      "sync": "live" if live else ("recent" if recent else "offline")})
    return web.json_response({"items": items, "this_device": business["desktop"]["id"]})


def _local_manage(action: str):
    @_local_only
    async def handler(request: web.Request) -> web.Response:
        business = _require_business(request)
        service = request.app[DEVICES]
        target = service.device(request.match_info["device_id"], business["tenant"]["id"])
        if target is None or target["kind"] != "mobile":
            return deny(404, "not_found", "Phone not found.")
        body = await _json_body(request)
        if action == "rename":
            label = str(body.get("label", "")).strip()[:60]
            if not label:
                return deny(400, "bad_request", "Enter a name.")
            with request.app[STORE]._tx() as c:
                c.execute("UPDATE devices SET label = ? WHERE id = ?", (label, target["id"]))
            return web.json_response(service.public(service.device(target["id"])))
        result = service.set_status(target, action, business["owner"]["id"], "from the shop computer" + (": " + str(body.get("reason"))[:150] if body.get("reason") else ""))
        if action != "active" and EVENTS in request.app:   # live connections of a removed phone are closed now, not at their next request
            request.app[EVENTS].disconnect_device(target["id"])
        return web.json_response(result)
    handler.__name__ = f"local_device_{action}"
    return handler


# ------------------------------------------------------------------ discovery on the Wi-Fi (the computer's address may change)
class Discovery(asyncio.DatagramProtocol):
    """Answers `MUNSHI-DISCOVER <hub id>` with `MUNSHI-HUB <hub id> <port>`. A phone that already knows this computer's id finds it
    again after the router gives it a new address. Anyone else learns nothing: a wrong or missing id gets no answer. The answer is
    only a hint; the phone still checks the pinned certificate before it trusts the address."""

    def __init__(self, state: HubState):
        self.state = state
        self.transport = None

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data: bytes, addr):
        if len(data) > 100 or not private_peer(addr[0]):
            return
        if data.decode(errors="ignore").strip() == f"MUNSHI-DISCOVER {self.state.hub_id}":
            self.transport.sendto(f"MUNSHI-HUB {self.state.hub_id} {self.state.lan_port}".encode(), addr)


def install(app: web.Application, state: HubState, *, allow_plaintext_records: bool | None = None) -> None:
    """Turn a Munshi app into a shop server. Call before the app starts."""
    app[HUB] = state
    # The shop's own tables: in the shop's encrypted database on this computer (records.py). A plain file only in development.
    if allow_plaintext_records is None:
        allow_plaintext_records = os.environ.get("MUNSHI_ENV", "development").strip().lower() == "development"
    records, recovery, problem = open_shop_records(state.directory / "shop", allow_plaintext_records)
    state.records_problem, state.recovery_key = problem, recovery
    if records is not None:
        app[RECORDS] = records

        async def close_records(_app):
            records.close()

        app.on_cleanup.append(close_records)
    # The POS agent: the shop's POS data, read on this computer. It reads the shop's own Munshi database through a
    # read-only connection of its own, or an existing POS file the owner points it at (hub/pos.py).
    from . import pos as hub_pos

    hub_pos.install(app, state.directory, shop_reader=records.db.reader if records is not None else None)
    app[STORE].extend(CERT_SCHEMA)
    if CLOUD_AUTH in app:
        app[CLOUD_AUTH].enroll = lambda owner, shop, tenant: enroll_this_computer(app, owner, shop, tenant)
    incidents.install(app, state.directory)
    app.middlewares.insert(0, guard)
    app.middlewares.insert(1, local_cors)
    r = app.router
    r.add_get("/v1/hub/hello", hello)
    r.add_post("/v1/hub/certificate", certificate)
    r.add_get("/local/status", local_status)
    r.add_post("/local/setup", local_setup)
    r.add_post("/local/recovery/seen", local_recovery_seen)
    r.add_post("/local/pairing", local_pairing_start)
    r.add_get("/local/pairing/pending", local_pairing_pending)
    r.add_post("/local/pairing/{pairing_id}/decision", local_pairing_decision)
    r.add_get("/local/devices", local_devices)
    for action, status in (("rename", "rename"), ("suspend", "suspended"), ("resume", "active"), ("revoke", "revoked")):
        r.add_post(f"/local/devices/{{device_id}}/{action}", _local_manage(status))

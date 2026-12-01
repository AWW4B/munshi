"""Paired phones on the Shop PC: certificates, the one pairing code, the listener phones
connect to, and the relay link for when they are away.

A phone talks TLS to this computer only. It trusts the computer because the certificate's
fingerprint came in the pairing code; the computer trusts the phone because it presents a
certificate this computer issued for a key that never leaves the phone. The relay in
between copies bytes it cannot read.
"""
import asyncio
import datetime as dt
import hashlib
import ipaddress
import json
import logging
import os
import secrets
import socket
import ssl
import threading
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from . import cloud
from .db import DATA_DIR, connect, shop_now

logger = logging.getLogger("universapos.phones")
FOLDER = DATA_DIR / "phones"
PORT = int(os.environ.get("POS_PHONE_PORT", "47843"))
DISCOVERY_PORT = 47844
PAIRING_SECONDS = 180
_lock = threading.Lock()
_pairing: dict | None = None  # the shop computer has at most one open pairing code
_started: dict = {}


def init(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS paired_devices ("
        "id TEXT PRIMARY KEY, business_id INTEGER NOT NULL, user_id INTEGER NOT NULL, label TEXT, "
        "cert_sha256 TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, last_seen TEXT, revoked_at TEXT)")


# ------------------------------------------------------------------ certificates
def _name(text):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])


def _write_key(path, key):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))


def _certificate(subject, public_key, issuer_name, issuer_key, usage=None, ca=False):
    now = dt.datetime.now(dt.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(issuer_name)
               .public_key(public_key).serial_number(x509.random_serial_number())
               .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=3650))
               .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if usage:
        builder = builder.add_extension(x509.ExtendedKeyUsage([usage]), critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


def identity() -> dict:
    """This computer's permanent id, server certificate and device authority, made once."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    meta = FOLDER / "identity.json"
    if not meta.is_file():
        server_key, ca_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        server = _certificate("Universal POS shop", server_key.public_key(), _name("Universal POS shop"),
                              server_key, ExtendedKeyUsageOID.SERVER_AUTH)
        ca = _certificate("Universal POS devices", ca_key.public_key(), _name("Universal POS devices"), ca_key, ca=True)
        _write_key(FOLDER / "server.key", server_key)
        _write_key(FOLDER / "ca.key", ca_key)
        (FOLDER / "server.pem").write_bytes(server.public_bytes(serialization.Encoding.PEM))
        (FOLDER / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
        meta.write_text(json.dumps({
            "hub_id": secrets.token_hex(12),
            "fingerprint": hashlib.sha256(server.public_bytes(serialization.Encoding.DER)).hexdigest()}), encoding="utf-8")
    return json.loads(meta.read_text(encoding="utf-8"))


def check_code(fingerprint: str) -> str:
    """Ten characters of the fingerprint, for people who type instead of scanning."""
    bits = int.from_bytes(bytes.fromhex(fingerprint)[:7], "big") >> 6
    text = "".join("ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[(bits >> shift) & 31] for shift in range(45, -1, -5))
    return f"{text[:5]}-{text[5:]}"


def _b64(value: str) -> int:
    import base64
    return int.from_bytes(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)), "big")


def _issue(jwk: dict, device_id: str):
    """A certificate for the phone's own P-256 key."""
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ValueError("Unsupported phone key.")
    public = ec.EllipticCurvePublicNumbers(_b64(jwk["x"]), _b64(jwk["y"]), ec.SECP256R1()).public_key()
    ca = x509.load_pem_x509_certificate((FOLDER / "ca.pem").read_bytes())
    key = serialization.load_pem_private_key((FOLDER / "ca.key").read_bytes(), None)
    cert = _certificate(device_id, public, ca.subject, key, ExtendedKeyUsageOID.CLIENT_AUTH)
    return (cert.public_bytes(serialization.Encoding.PEM).decode(),
            hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest())


# ------------------------------------------------------------------ pairing
def addresses() -> list:
    found = []
    try:
        # the address used to reach the network, then any others; nothing is sent
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            found.append(probe.getsockname()[0])
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    usable = [a for a in dict.fromkeys(found) if not ipaddress.ip_address(a).is_loopback and not a.startswith("169.254.")]
    return [f"{a}:{PORT}" for a in usable[:4]]


def start_pairing(business_id: int, user_id: int, business: str) -> dict:
    """Open the one pairing code; any earlier one stops working."""
    global _pairing
    me = identity()
    code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(10))
    with _lock:
        _pairing = {"id": secrets.token_urlsafe(18), "code": code, "business_id": business_id,
                    "user_id": user_id, "business": business, "expires": time.time() + PAIRING_SECONDS,
                    "attempts": 0, "device": None}
        pairing = dict(_pairing)
    payload = {"h": me["hub_id"], "a": addresses(), "f": me["fingerprint"], "p": pairing["id"], "c": code,
               "n": business[:60], "r": cloud.shop_id(business_id)}
    return {"pairing_id": pairing["id"], "payload": payload, "code": code, "check_code": check_code(me["fingerprint"]),
            "addresses": payload["a"], "expires_in": PAIRING_SECONDS}


def pairing_state(pairing_id: str) -> dict:
    with _lock:
        current = _pairing
        if not current or current["id"] != pairing_id:
            return {"state": "closed"}
        if current["device"]:
            return {"state": "paired", "device": current["device"]}
        if current["expires"] < time.time():
            return {"state": "expired"}
        return {"state": "waiting", "expires_in": int(current["expires"] - time.time())}


def cancel_pairing(pairing_id: str) -> None:
    global _pairing
    with _lock:
        if _pairing and _pairing["id"] == pairing_id:
            _pairing = None


def claim(payload: dict) -> dict:
    """A phone uses the code. It works once, only while the code is open."""
    global _pairing
    code = str(payload.get("code") or "").upper().replace("-", "").replace(" ", "")
    with _lock:
        current = _pairing
        if not current or current["device"] or current["expires"] < time.time():
            raise PermissionError("This code is no longer valid. Show a new one on the computer.")
        # typed pairing has no pairing id; a scanned one must match
        given = str(payload.get("pairing_id") or "")
        if (given and given != current["id"]) or not secrets.compare_digest(code, current["code"]):
            current["attempts"] += 1
            if current["attempts"] >= 5:
                _pairing = None
            raise PermissionError("That code is not right.")
        device_id = "dev_" + secrets.token_hex(8)
        certificate, fingerprint = _issue(payload.get("jwk") or {}, device_id)
        label = str(payload.get("platform") or "Phone")[:60]
        conn = connect()
        try:
            init(conn)
            conn.execute("INSERT INTO paired_devices(id,business_id,user_id,label,cert_sha256,created_at) "
                         "VALUES(?,?,?,?,?,?)", (device_id, current["business_id"], current["user_id"], label,
                                                 fingerprint, shop_now()))
            conn.commit()
        finally:
            conn.close()
        current["device"] = {"id": device_id, "label": label}
        return {"pairing_id": current["id"], "device_id": device_id, "certificate": certificate,
                "business": current["business"], "verification_words": ""}


def device_for(fingerprint: str):
    """(device row, user row) for a certificate fingerprint; the user row is None when
    the phone is revoked or its user was switched off."""
    conn = connect()
    try:
        init(conn)
        device = conn.execute("SELECT * FROM paired_devices WHERE cert_sha256=?", (fingerprint,)).fetchone()
        if not device:
            return None, None
        user = None
        if not device["revoked_at"]:
            user = conn.execute(
                "SELECT u.* FROM users u JOIN businesses b ON b.id=u.business_id AND b.is_active=1 "
                "WHERE u.id=? AND u.business_id=? AND u.is_active=1", (device["user_id"], device["business_id"])).fetchone()
            conn.execute("UPDATE paired_devices SET last_seen=? WHERE id=?", (shop_now(), device["id"]))
            conn.commit()
        return dict(device), dict(user) if user else None
    finally:
        conn.close()


# ------------------------------------------------------------------ the listener
# What a phone may reach. Everything else, including pairing itself, is desktop only.
PHONE_PATHS = ("/api/ai/status", "/api/ai/ask", "/api/ai/confirm", "/api/ai/chat", "/api/ai/transcribe", "/api/ai/tts",
               "/api/mobile/", "/api/auth/me", "/api/analytics/restock", "/api/ledger/pages")
OPEN_PATHS = ("/v1/hub/hello", "/v1/pairing/claim", "/app/")


def start() -> int:
    """Listen for phones on the shop network (idempotent). Returns the port."""
    with _lock:
        if _started:
            return _started["port"]
        identity()
        import uvicorn
        from uvicorn.protocols.http.h11_impl import H11Protocol
        from .main import app

        class PhoneProtocol(H11Protocol):
            """Marks every request with the certificate its connection presented."""

            def connection_made(self, transport):
                super().connection_made(transport)
                tls = transport.get_extra_info("ssl_object")
                der = tls.getpeercert(binary_form=True) if tls else None
                presented = hashlib.sha256(der).hexdigest() if der else ""
                inner = self.app

                async def marked(scope, receive, send):
                    await inner({**scope, "pos_phone": presented}, receive, send)

                self.app = marked

        config = uvicorn.Config(app, host="0.0.0.0", port=PORT, http=PhoneProtocol, access_log=False,
                                log_level="warning", lifespan="off", server_header=False, ssl_certfile=str(FOLDER / "server.pem"),
                                ssl_keyfile=str(FOLDER / "server.key"), ssl_ca_certs=str(FOLDER / "ca.pem"),
                                ssl_cert_reqs=ssl.CERT_OPTIONAL, proxy_headers=False, timeout_keep_alive=75)
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None
        threading.Thread(target=server.run, daemon=True).start()
        threading.Thread(target=_discovery, daemon=True).start()
        start_relay()
        _started.update(port=PORT, server=server)
        return PORT


_relay_started = threading.Event()


def start_relay() -> None:
    """The outgoing connection to the online service (idempotent). It opens no port on this computer."""
    if not _relay_started.is_set():
        _relay_started.set()
        threading.Thread(target=lambda: asyncio.run(_relay()), daemon=True).start()


async def _web(url: str, headers: dict, pipe: str):
    """One web dashboard request: bytes in, encrypted answer out."""
    import websockets

    from . import web_dashboard
    try:
        async with websockets.connect(f"{url}/data/{pipe}", additional_headers=headers, max_size=70_000) as ws:
            asked = await asyncio.wait_for(ws.recv(), 15)
            reply = await asyncio.to_thread(web_dashboard.answer, asked) if isinstance(asked, bytes) else None
            await ws.send(reply or b"")
            await asyncio.wait_for(ws.wait_closed(), 15)
    except Exception as exc:  # noqa: BLE001 - the browser asks again
        logger.info("Dashboard request not answered: %s", type(exc).__name__)


def _discovery() -> None:
    """Answer a paired phone looking for this computer after its address changed."""
    hub = identity()["hub_id"]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
            listener.bind(("0.0.0.0", DISCOVERY_PORT))
            while True:
                data, sender = listener.recvfrom(128)
                if data.decode("ascii", "ignore").strip() == f"UPOS-DISCOVER {hub}":
                    listener.sendto(f"UPOS-SHOP {hub} {PORT}".encode(), sender)
    except OSError as exc:
        logger.warning("Phone discovery is unavailable: %s", exc)


# ------------------------------------------------------------------ the relay link
relay_state = {"connected": False}


async def _copy_to_socket(ws, writer):
    async for frame in ws:
        writer.write(frame)
        await writer.drain()


async def _copy_to_relay(reader, ws):
    while data := await reader.read(32_768):
        await ws.send(data)


async def _pipe(url: str, headers: dict, pipe: str):
    import websockets
    try:
        # close_timeout: on a slow link, closing must wait until buffered bytes have left, or they are lost
        async with websockets.connect(f"{url}/data/{pipe}", additional_headers=headers, max_size=70_000,
                                      close_timeout=600, ping_timeout=None) as ws:
            reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
            tasks = [asyncio.create_task(_copy_to_socket(ws, writer)), asyncio.create_task(_copy_to_relay(reader, ws))]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                task.cancel()
            writer.close()
    except Exception as exc:  # noqa: BLE001 - one phone connection must not end the link
        logger.warning("Relay connection ended: %s", type(exc).__name__)


def _relay_key() -> str:
    """The computer's online key. A shop that paired a phone while offline registers here once the internet is back,
    so that phone can later reach it from other networks."""
    conn = connect()
    try:
        init(conn)
        from . import web_dashboard
        waiting = [r["business_id"] for r in conn.execute(
            "SELECT DISTINCT business_id FROM paired_devices WHERE revoked_at IS NULL")]
        for business in waiting + web_dashboard.enabled_businesses(conn):
            if not cloud.token(conn, business):
                try:
                    cloud.ensure_registered(conn, business)
                except (cloud.Offline, cloud.Refused):
                    break  # tried again on the next round
        return cloud.any_token(conn)
    finally:
        conn.close()


async def _relay():
    """Keep a connection to the relay, so a phone elsewhere can ask to be let in."""
    import websockets
    url = cloud.URL.replace("https://", "wss://").replace("http://", "ws://") + "/v1/relay"
    wait, pipes = 2, set()
    while True:
        try:
            key = await asyncio.to_thread(_relay_key)
        except Exception as exc:  # noqa: BLE001 - never let this stop the relay loop
            logger.warning("Could not prepare the relay: %s", type(exc).__name__)
            key = ""
        if key:
            headers = {"Authorization": f"Bearer {key}"}
            try:
                async with websockets.connect(f"{url}/hub", additional_headers=headers, ping_interval=25) as control:
                    relay_state["connected"], wait = True, 2
                    async for pipe in control:
                        kind, _, rest = str(pipe).rpartition(":")
                        task = asyncio.create_task((_web if kind == "web" else _pipe)(url, headers, rest))
                        pipes.add(task)
                        task.add_done_callback(pipes.discard)
            except Exception as exc:  # noqa: BLE001 - offline is normal
                logger.info("Relay unavailable: %s", type(exc).__name__)
            relay_state["connected"] = False
        await asyncio.sleep(wait)
        wait = min(wait * 2, 30)

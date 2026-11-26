"""Acceptance test: one shop computer, three phones (docs/DESKTOP_HUB.md, "Acceptance test").

The real shop server runs here with its real listeners: plain HTTP on 127.0.0.1 for the desktop, and TLS with client certificates
for the phones. Each simulated phone has its own P-256 key, pins the server certificate the way the Android app does, pairs with a
code, waits for the owner's approval, collects its certificate and from then on talks over mutual TLS, exactly as the app does.
"""

from __future__ import annotations

import asyncio
import json
import ssl
import time
import uuid
from pathlib import Path

import aiohttp
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from munshi_cloud.devices import jose
from munshi_cloud.hub.run import start
from munshi_cloud.hub.server import private_peer
from munshi_cloud.hub.tls import check_code

PASSWORD = "correct horse battery"


class Desktop:
    def __init__(self, hub):
        self.hub = hub
        self.url = f"http://127.0.0.1:{hub.local_port}"
        self.http = aiohttp.ClientSession()
        self.token = None

    async def local(self, method, path, body=None, secret=None):
        headers = {"Authorization": f"Bearer {secret or self.hub.state.secret}", "Origin": "http://tauri.localhost"}
        async with self.http.request(method, self.url + path, json=body, headers=headers) as r:
            return r.status, await r.json(), r.headers

    async def api(self, method, path, body=None):
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        async with self.http.request(method, self.url + path, json=body, headers=headers) as r:
            return r.status, await r.json()

    async def login(self, username="owner", password=PASSWORD):
        status, data = await self.api("POST", "/api/auth/login", {"username": username, "password": password})
        assert status == 200, data
        self.token = data["token"]


class Phone:
    """What the Android app does, in Python: its own key, a pinned server certificate, then a client certificate."""

    def __init__(self, name: str, hub, tmp: Path):
        self.name, self.hub, self.tmp = name, hub, tmp
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.jwk = jose.public_jwk(self.key.public_key())
        self.kid = jose.thumbprint(self.jwk)
        self.base = f"https://127.0.0.1:{hub.state.lan_port}"
        self.cert_files = None
        self.http = None
        self.token = None
        self.device_id = None
        self.events: list[dict] = []
        self._stream = None

    def _context(self) -> ssl.SSLContext:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False                     # pinned instead: we trust exactly the certificate from the QR code
        ctx.load_verify_locations(cadata=self.hub.state.tls.server_cert_path.read_text())
        if self.cert_files:
            ctx.load_cert_chain(*self.cert_files)
        return ctx

    async def connect(self):
        if self.http:
            await self.http.close()
        self.http = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=self._context(), force_close=True))

    def proof(self, method, path, body: bytes, embed=False, token=None):
        claims = {"htm": method, "htu": path, "iat": int(time.time()), "jti": uuid.uuid4().hex, "bh": jose.body_hash(body)}
        if token:
            claims["ath"] = jose.body_hash(token.encode())
        return jose.sign(self.key, claims, {"jwk": self.jwk} if embed else {"kid": self.kid})

    async def signed(self, method, path, payload=None, embed=False):
        body = json.dumps(payload).encode() if payload is not None else b""
        headers = {"Munshi-Proof": self.proof(method, path, body, embed), "Content-Type": "application/json"}
        async with self.http.request(method, self.base + path, data=body if payload is not None else None, headers=headers) as r:
            return r.status, await r.json()

    async def claim(self, pairing):
        qr = json.loads(pairing["qr"])
        assert qr["f"] == self.hub.state.tls.server_fingerprint() and qr["p"] == pairing["pairing_id"]
        status, data = await self.signed("POST", "/v1/pairing/claim", {"pairing_id": qr["p"], "code": qr["c"], "jwk": self.jwk, "platform": f"Android 15 ({self.name})",
                                                                       "app_version": "0.2.0", "key_protection": "tee"}, embed=True)
        assert status == 201, data
        self.device_id = data["device_id"]
        return data

    async def collect_certificate(self):
        status, data = await self.signed("POST", "/v1/hub/certificate", {})
        if status != 200:
            return status, data
        cert = self.tmp / f"{self.name}.crt"
        key = self.tmp / f"{self.name}.key"
        cert.write_text(data["certificate"])
        key.write_bytes(self.key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        self.cert_files = (str(cert), str(key))
        await self.connect()
        return status, data

    async def api(self, method, path, body=None, key=None):
        headers = {"X-Munshi-Client": self.name}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if key:
            headers["Idempotency-Key"] = key
        async with self.http.request(method, self.base + path, json=body, headers=headers) as r:
            data = await r.json() if "json" in r.headers.get("Content-Type", "") else {"text": await r.text()}
            return r.status, data

    async def login(self, username="owner", password=PASSWORD):
        status, data = await self.api("POST", "/api/auth/login", {"username": username, "password": password})
        if status == 200:
            self.token = data["token"]
        return status, data

    async def listen(self):
        """Hold /api/events open in the background, like the shop app does."""
        ready = asyncio.Event()

        async def run():
            try:
                async with self.http.get(self.base + "/api/events", headers={"Authorization": f"Bearer {self.token}"}) as r:
                    async for raw in r.content:
                        line = raw.decode().strip()
                        if line.startswith("event: hello"):
                            ready.set()
                        elif line.startswith("data:") and '"changed"' in line:
                            self.events.append(json.loads(line[5:]))
            except (aiohttp.ClientError, asyncio.CancelledError):
                pass
            finally:
                ready.set()

        self._stream = asyncio.create_task(run())
        await asyncio.wait_for(ready.wait(), 5)

    async def stop_listening(self):
        if self._stream:
            self._stream.cancel()
            await asyncio.gather(self._stream, return_exceptions=True)
            self._stream = None

    async def close(self):
        await self.stop_listening()
        if self.http:
            await self.http.close()


async def wait_for(predicate, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(0.05)
    return predicate()


@pytest.fixture
async def shop(tmp_path):
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False)
    desktop = Desktop(hub)
    phones = []
    yield hub, desktop, phones, tmp_path
    for phone in phones:
        await phone.close()
    await desktop.http.close()
    await hub.stop()


async def set_up(desktop):
    status, data, _ = await desktop.local("POST", "/local/setup", {"business": "Bilal Medical Store", "username": "owner", "password": PASSWORD})
    assert status == 201, data
    assert data["setup_done"] and data["business"] == "Bilal Medical Store"
    return data


async def pair(hub, desktop, phones, tmp, name):
    status, pairing, _ = await desktop.local("POST", "/local/pairing", {"label": name})
    assert status == 201, pairing
    phone = Phone(name, hub, tmp)
    phones.append(phone)
    await phone.connect()
    claimed = await phone.claim(pairing)
    # Before approval the phone has no certificate and cannot reach anything but the pairing steps.
    assert (await phone.collect_certificate())[0] == 401
    assert (await phone.api("GET", "/api/me"))[0] == 401
    status, pending, _ = await desktop.local("GET", "/local/pairing/pending")
    waiting = [p for p in pending["items"] if p["id"] == phone.device_id]
    assert waiting and waiting[0]["verification_words"] == claimed["verification_words"]    # the owner compares these words on both screens
    status, decided, _ = await desktop.local("POST", f"/local/pairing/{pairing['pairing_id']}/decision", {"approve": True})
    assert status == 200 and decided["status"] == "active"
    status, cert = await phone.collect_certificate()
    assert status == 200 and cert["business"] == "Bilal Medical Store", cert
    status, hello = await phone.api("GET", "/v1/hub/hello")
    assert hello["paired"] is True and hello["business"] == "Bilal Medical Store"
    assert (await phone.login())[0] == 200
    return phone


async def test_one_computer_three_phones_end_to_end(shop):
    hub, desktop, phones, tmp = shop
    # 1-2. The desktop starts its server; the first run sets up the business.
    status, before, _ = await desktop.local("GET", "/local/status")
    assert status == 200 and before["setup_done"] is False and before["lan"]["listening"]
    await set_up(desktop)
    await desktop.login()
    # 3-7. Three phones pair, one after another.
    p1 = await pair(hub, desktop, phones, tmp, "Counter phone")
    p2 = await pair(hub, desktop, phones, tmp, "Salesman 1")
    p3 = await pair(hub, desktop, phones, tmp, "Salesman 2")
    # 8. All three appear in device management, separately named and active.
    for phone in phones:
        await phone.listen()
    status, devices, _ = await desktop.local("GET", "/local/devices")
    mobiles = {d["id"]: d for d in devices["items"] if d["kind"] == "mobile"}
    assert set(mobiles) == {p1.device_id, p2.device_id, p3.device_id}
    assert {d["label"] for d in mobiles.values()} == {"Counter phone", "Salesman 1", "Salesman 2"}
    assert all(d["status"] == "active" and d["has_certificate"] and d["connected"] for d in mobiles.values())
    status, summary, _ = await desktop.local("GET", "/local/status")
    assert summary["phones"] == {"active": 3, "pending": 0, "connected": 3}

    # 9-10. A business operation from phone 1 reaches the real database on the computer.
    status, draft = await p1.api("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Rehman", "amount": 5000}})
    assert status == 200, draft
    status, done = await p1.api("POST", f"/api/entries/{draft['id']}/confirm", {}, key=uuid.uuid4().hex)
    assert status == 200 and done["status"] == "confirmed", done
    # 11. The desktop sees it.
    status, payments = await desktop.api("GET", "/api/entries?kind=payments")
    assert status == 200 and [e for e in payments["items"] if e["id"] == draft["id"] and "Rehman" in e["party"]], payments
    # 12. The other phones are told something changed (and read the same record themselves).
    assert await wait_for(lambda: any(e["topic"] == "entries" for e in p2.events) and any(e["topic"] == "entries" for e in p3.events))
    assert all(e["by"] == "Counter phone" for e in p2.events)
    status, seen = await p2.api("GET", "/api/entries?kind=payments")
    assert status == 200 and len(seen["items"]) == len(payments["items"])

    # 13-14. Phone 3 drops off the Wi-Fi; the others keep working.
    await p3.close()
    assert await wait_for(lambda: p3.device_id not in hub.app[__import__("munshi_cloud.sync", fromlist=["EVENTS"]).EVENTS].connected_devices())
    status, _ = await p2.api("POST", "/api/stock/adjust", {"product_id": "Panadol", "change": -3, "reason": "broken"}, key=uuid.uuid4().hex)
    assert status == 200
    assert await wait_for(lambda: any(e["topic"] == "stock" for e in p1.events))
    status, devices, _ = await desktop.local("GET", "/local/devices")
    assert {d["id"]: d for d in devices["items"]}[p3.device_id]["connected"] is False
    # 15. Phone 3 comes back: same key, same certificate, its session still valid; nothing to set up again.
    await p3.connect()
    status, me = await p3.api("GET", "/api/me")
    assert status == 200 and me["username"] == "owner"
    await p3.listen()

    # 16. The owner removes phone 2 on the desktop. It loses access at once; the others do not.
    status, revoked, _ = await desktop.local("POST", f"/local/devices/{p2.device_id}/revoke", {"reason": "phone lost"})
    assert status == 200 and revoked["status"] == "revoked"
    status, refused = await p2.api("GET", "/api/me")
    assert status == 401 and refused["code"] == "device_revoked"
    assert (await p2.login())[0] == 401                                        # signing in again does not help
    assert (await p2.api("GET", "/app/"))[0] == 401                            # nor do the pages
    assert (await p2.signed("POST", "/v1/hub/certificate", {}))[0] == 401     # nor asking for a new certificate
    assert (await p1.api("GET", "/api/me"))[0] == 200 and (await p3.api("GET", "/api/me"))[0] == 200


async def test_retried_writes_are_recorded_once(shop):
    """A phone whose connection dropped after sending retries with the same key: one stock change, one confirmation."""
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    phone = await pair(hub, desktop, phones, tmp, "Counter")
    key = uuid.uuid4().hex
    body = {"product_id": "Surf Excel", "change": -2, "reason": "sold"}
    results = await asyncio.gather(*[phone.api("POST", "/api/stock/adjust", body, key=key) for _ in range(3)])   # concurrent duplicates
    results.append(await phone.api("POST", "/api/stock/adjust", body, key=key))                                    # and a late retry
    assert all(status in (200, 409) for status, _ in results), results
    store = hub.app[__import__("munshi_cloud.api", fromlist=["STORE"]).STORE]
    assert store._one("SELECT COUNT(*) AS n FROM stock_adjustments WHERE product = 'Surf Excel'")["n"] == 1
    # A different key is a different action.
    assert (await phone.api("POST", "/api/stock/adjust", body, key=uuid.uuid4().hex))[0] == 200
    assert store._one("SELECT COUNT(*) AS n FROM stock_adjustments WHERE product = 'Surf Excel'")["n"] == 2
    # Two devices confirming the same draft: saved once, the second is told it was already handled.
    desktop_token = (await desktop.login()) or desktop.token
    status, draft = await phone.api("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Aslam", "amount": 700}})
    outcomes = await asyncio.gather(phone.api("POST", f"/api/entries/{draft['id']}/confirm", {}), desktop.api("POST", f"/api/entries/{draft['id']}/confirm", {}))
    assert sorted(s for s, _ in outcomes) in ([200, 200], [200, 409])
    assert store._one("SELECT COUNT(*) AS n FROM entries WHERE party = 'Aslam' AND status = 'confirmed'")["n"] == 1


async def test_wifi_listener_refuses_everything_else(shop):
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    stranger = Phone("stranger", hub, tmp)
    phones.append(stranger)
    await stranger.connect()
    # No certificate: only the pairing steps answer.
    status, hello = await stranger.api("GET", "/v1/hub/hello")
    assert status == 200 and hello["paired"] is False and "business" not in hello
    for path in ("/api/me", "/app/", "/api/events"):
        assert (await stranger.api("GET", path))[0] == 401
    # Never on the Wi-Fi: staff pages, the operator API, the agent link, the desktop's management API, the public site.
    phone = await pair(hub, desktop, phones, tmp, "Owner phone")
    for path in ("/admin/", "/api/admin/tenants", "/local/status", "/local/devices", "/agent/ws", "/", "/v1/devices", "/dev/"):
        status, _ = await phone.api("GET", path)
        assert status == 404, path
    assert (await phone.api("POST", "/api/data/delete", {}))[0] == 404
    # A session made elsewhere (the desktop's own window) is useless from a phone, even with a valid certificate.
    await desktop.login()
    phone.token = desktop.token
    assert (await phone.api("GET", "/api/me"))[0] == 401
    # A staff account cannot sign in on a phone of this shop.
    store = hub.app[__import__("munshi_cloud.api", fromlist=["STORE"]).STORE]
    from munshi_cloud.security import hash_password
    store.create_user(None, "ops", hash_password(PASSWORD), "staff")
    phone.token = None
    assert (await phone.login("ops"))[0] == 401


async def test_pairing_codes_are_short_lived_single_use_and_need_approval(shop):
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    status, pairing, _ = await desktop.local("POST", "/local/pairing", {"label": "A"})
    qr = json.loads(pairing["qr"])
    assert pairing["expires_at"] - time.time() <= 300
    assert set(qr) == {"t", "v", "h", "a", "f", "p", "c", "n"} and qr["f"] == hub.state.tls.server_fingerprint()
    assert pairing["check_code"] == check_code(qr["f"])
    first = Phone("first", hub, tmp); phones.append(first); await first.connect()
    await first.claim(pairing)
    second = Phone("second", hub, tmp); phones.append(second); await second.connect()
    status, _ = await second.signed("POST", "/v1/pairing/claim", {"pairing_id": qr["p"], "code": qr["c"], "jwk": second.jwk, "platform": "x"}, embed=True)
    assert status == 400                                       # the code was used
    # Rejected on the desktop: the phone never gets a certificate.
    await desktop.local("POST", f"/local/pairing/{pairing['pairing_id']}/decision", {"approve": False})
    assert (await first.collect_certificate())[0] == 401
    # Wrong codes burn the pairing after five tries.
    status, pairing, _ = await desktop.local("POST", "/local/pairing", {"label": "B"})
    guesser = Phone("guesser", hub, tmp); phones.append(guesser); await guesser.connect()
    for _ in range(5):
        status, _ = await guesser.signed("POST", "/v1/pairing/claim", {"pairing_id": pairing["pairing_id"], "code": "AAAAAAAA", "jwk": guesser.jwk, "platform": "x"}, embed=True)
        assert status == 400
    real = json.loads(pairing["qr"])["c"]
    status, _ = await guesser.signed("POST", "/v1/pairing/claim", {"pairing_id": pairing["pairing_id"], "code": real, "jwk": guesser.jwk, "platform": "x"}, embed=True)
    assert status == 400


async def test_management_api_needs_the_shell_secret_and_answers_cors_only_for_the_app(shop):
    hub, desktop, phones, tmp = shop
    status, _, _ = await desktop.local("GET", "/local/status", secret="wrong")
    assert status == 401
    status, _, headers = await desktop.local("GET", "/local/status")
    assert headers.get("Access-Control-Allow-Origin") == "http://tauri.localhost"
    async with desktop.http.get(desktop.url + "/local/status", headers={"Authorization": f"Bearer {hub.state.secret}", "Origin": "https://evil.example"}) as r:
        assert "Access-Control-Allow-Origin" not in r.headers
    await set_up(desktop)
    status, again, _ = await desktop.local("POST", "/local/setup", {"business": "X", "username": "y", "password": PASSWORD})
    assert status == 409                                       # setup runs once


async def test_suspend_and_resume_a_phone(shop):
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    phone = await pair(hub, desktop, phones, tmp, "Counter")
    await desktop.local("POST", f"/local/devices/{phone.device_id}/suspend", {})
    status, data = await phone.api("GET", "/api/me")
    assert status == 401 and data["code"] == "device_suspended"
    await desktop.local("POST", f"/local/devices/{phone.device_id}/resume", {})
    assert (await phone.login())[0] == 200 and (await phone.api("GET", "/api/me"))[0] == 200
    status, renamed, _ = await desktop.local("POST", f"/local/devices/{phone.device_id}/rename", {"label": "Ali's phone"})
    assert renamed["label"] == "Ali's phone"


async def test_server_identity_survives_a_restart(tmp_path):
    hub = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False)
    fp, hub_id = hub.state.tls.server_fingerprint(), hub.state.hub_id
    await hub.stop()
    again = await start(tmp_path / "hub", lan_host="127.0.0.1", lan_port=0, discovery=False)
    try:
        assert again.state.tls.server_fingerprint() == fp and again.state.hub_id == hub_id
        assert again.state.secret != hub.state.secret                       # the management secret is new on every start
    finally:
        await again.stop()


def test_only_private_network_addresses_count_as_the_shop_wifi():
    for ok in ("192.168.1.20", "10.0.0.5", "172.16.3.4", "127.0.0.1", "::1", "fe80::1", "::ffff:192.168.1.9"):
        assert private_peer(ok), ok
    for bad in ("8.8.8.8", "2001:4860::8888", "", None, "not an ip"):
        assert not private_peer(bad), bad


async def test_a_typed_code_finds_the_pairing_without_its_id(shop):
    """The manual path: the phone knows only the address, the code and the check code. The claim answer carries the pairing id it then polls."""
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    status, pairing, _ = await desktop.local("POST", "/local/pairing", {"label": "typed"})
    phone = Phone("typed", hub, tmp); phones.append(phone); await phone.connect()
    typed = pairing["code"][:4] + "-" + pairing["code"][4:]
    status, data = await phone.signed("POST", "/v1/pairing/claim", {"pairing_id": "", "code": typed.lower(), "jwk": phone.jwk, "platform": "x"}, embed=True)
    assert status == 201 and data["pairing_id"] == pairing["pairing_id"], data
    status, state = await phone.signed("GET", f"/v1/pairing/{data['pairing_id']}")
    assert status == 200 and state["device_status"] == "pending"
    status, _ = await phone.signed("POST", "/v1/pairing/claim", {"pairing_id": "", "code": "ZZZZ-ZZZZ", "jwk": phone.jwk, "platform": "x"}, embed=True)
    assert status == 400


async def test_local_api_accepts_the_owner_session_but_not_a_salesman_or_the_wifi(shop):
    hub, desktop, phones, tmp = shop
    await set_up(desktop)
    await desktop.login()
    owner = {"Authorization": f"Bearer {desktop.token}"}
    async with desktop.http.get(desktop.url + "/local/devices", headers=owner) as r:
        assert r.status == 200
    async with desktop.http.post(desktop.url + "/local/pairing", json={"label": "Shop phone"}, headers=owner) as r:
        assert r.status == 201
    store = hub.app[__import__("munshi_cloud.api", fromlist=["STORE"]).STORE]
    from munshi_cloud.security import hash_password
    tenant = store._one("SELECT id FROM tenants LIMIT 1")
    store.create_user(tenant["id"], "till", hash_password(PASSWORD), "salesman")
    await desktop.login("till")
    async with desktop.http.get(desktop.url + "/local/devices", headers={"Authorization": f"Bearer {desktop.token}"}) as r:
        assert r.status == 401
    # The Wi-Fi listener never answers /local/*, whatever the session.
    phone = await pair(hub, desktop, phones, tmp, "Owner phone")
    await desktop.login()
    phone.token = desktop.token
    assert (await phone.api("GET", "/local/devices"))[0] == 404

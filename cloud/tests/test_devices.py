"""Device trust: enrolment, proofs, pairing, revocation (product plan M2). A FakeDevice plays the part of Munshi Desktop or Mobile,
holding a P-256 key and signing every request the way the real apps will."""

import json
import time
import uuid

import pytest
from conftest import FakeLLM
from cryptography.hazmat.primitives.asymmetric import ec
from harness import PASSWORD, make_env  # noqa: F401  (fixture)
from munshi_cloud import entitlements
from munshi_cloud.api import STORE
from munshi_cloud.devices import jose
from munshi_cloud.devices.auth import DEVICES


class FakeDevice:
    def __init__(self, env, kind="desktop"):
        self.env, self.kind = env, kind
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.jwk = jose.public_jwk(self.key.public_key())
        self.kid = jose.thumbprint(self.jwk)
        self.token = None
        self.device_id = None

    def proof(self, method, path, body=b"", token=None, *, embed=False, iat=None, jti=None, key=None, kid=None, **override):
        claims = {"htm": method, "htu": path, "iat": time.time() if iat is None else iat, "jti": jti or uuid.uuid4().hex, "bh": jose.body_hash(body)}
        if token:
            claims["ath"] = jose.body_hash(token.encode())
        claims.update(override)
        header = {"jwk": self.jwk} if embed else {"kid": kid or self.kid}
        return jose.sign(key or self.key, claims, header)

    async def call(self, method, path, payload=None, *, token="__own__", embed=False, **proof_args):
        body = json.dumps(payload).encode() if payload is not None else b""
        token = self.token if token == "__own__" else token
        headers = {"Munshi-Proof": self.proof(method, path, body, token, embed=embed, **proof_args), "Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        async with self.env.http.request(method, self.env.url + path, data=body or None, headers=headers) as r:
            return r.status, await r.json()

    async def enroll(self, owner_token, **extra):
        payload = {"jwk": self.jwk, "label": "Shop PC", "platform": "windows", "app_version": "2.0.0", "key_protection": "tpm", **extra}
        return await self.call("POST", "/v1/devices/enroll", payload, token=owner_token, embed=True)

    async def login(self, username="owner1", password=PASSWORD):
        status, body = await self.call("POST", "/v1/auth/session", {"username": username, "password": password}, token=None)
        if status == 200:
            self.token = body["token"]
        return status, body


@pytest.fixture
async def shop(make_env):
    env = await make_env(FakeLLM())
    desktop = FakeDevice(env)
    status, body = await desktop.enroll(env.token)
    assert status == 201, body
    desktop.device_id = body["id"]
    assert (await desktop.login())[0] == 200
    env.desktop = desktop
    return env


async def pair_phone(env, label="Ali's phone", approve=True):
    desktop, phone = env.desktop, FakeDevice(env, "mobile")
    status, started = await desktop.call("POST", "/v1/pairing/start", {"label": label})
    assert status == 201, started
    claim = {"pairing_id": started["pairing_id"], "code": started["code"], "jwk": phone.jwk, "platform": "android", "app_version": "2.0.0", "key_protection": "strongbox"}
    status, claimed = await phone.call("POST", "/v1/pairing/claim", claim, token=None, embed=True)
    assert status == 201, claimed
    phone.device_id, phone.pairing_id, phone.words = claimed["device_id"], started["pairing_id"], claimed["verification_words"]
    if approve:
        status, decided = await desktop.call("POST", f"/v1/pairing/{started['pairing_id']}/decision", {"approve": True})
        assert status == 200 and decided["status"] == "active", decided
    return phone, started


# ------------------------------------------------------------------ enrolment
async def test_the_owner_enrols_one_desktop_and_a_copied_key_or_other_user_cannot(make_env):
    env = await make_env(FakeLLM())
    env.add_user("sales1", "salesman")
    salesman_token = await env.login("sales1")
    first = FakeDevice(env)
    assert (await first.enroll(salesman_token))[0] == 401                             # only the owner enrols the shop's computer
    assert (await first.enroll(None))[0] == 401
    assert (await first.enroll("bogus"))[0] == 401
    status, body = await first.enroll(env.token)
    assert status == 201 and body["status"] == "active" and body["key_protection"] == "tpm" and "public_jwk" not in body
    second = FakeDevice(env)
    status, body = await second.enroll(env.token)
    assert status == 409 and body["code"] == "desktop_exists"
    status, replaced = await second.enroll(env.token, replace=True)
    assert status == 201
    assert (await first.call("GET", "/v1/devices/me", token=None))[1]["code"] == "device_revoked"     # the old computer lost its trust at once
    assert (await second.call("GET", "/v1/devices/me", token=None))[0] == 200
    assert (await FakeDevice.enroll(first, env.token))[1]["code"] in {"key_in_use", "desktop_exists"}


async def test_enrolment_rejects_bad_keys_and_proofs_from_a_different_key(make_env):
    env = await make_env(FakeLLM())
    device = FakeDevice(env)
    other = ec.generate_private_key(ec.SECP256R1())
    for jwk in ({"kty": "EC", "crv": "P-384", "x": "a", "y": "b"}, {"kty": "RSA", "n": "x", "e": "AQAB"}, {**device.jwk, "d": "secret"}, "nope", None):
        status, _ = await device.call("POST", "/v1/devices/enroll", {"jwk": jwk}, token=env.token, embed=True)
        assert status in (400, 401)
    # the body names one key but the proof is signed by another
    body = json.dumps({"jwk": device.jwk, "key_protection": "tpm"}).encode()
    proof = jose.sign(other, {"htm": "POST", "htu": "/v1/devices/enroll", "iat": time.time(), "jti": uuid.uuid4().hex, "bh": jose.body_hash(body), "ath": jose.body_hash(env.token.encode())}, {"jwk": device.jwk})
    async with env.http.post(env.url + "/v1/devices/enroll", data=body, headers={"Munshi-Proof": proof, "Authorization": f"Bearer {env.token}"}) as r:
        assert r.status == 401
    assert env.app[STORE]._one("SELECT COUNT(*) AS n FROM devices")["n"] == 0


# ------------------------------------------------------------------ proofs
async def test_a_proof_is_good_once_for_one_request_for_a_minute(shop):
    desktop, env = shop.desktop, shop
    ok = desktop.proof("GET", "/v1/devices/me")
    async def send(proof, method="GET", path="/v1/devices/me", data=None, auth=None):
        headers = {"Munshi-Proof": proof, **({"Authorization": f"Bearer {auth}"} if auth else {})}
        async with env.http.request(method, env.url + path, data=data, headers=headers) as r:
            return r.status, (await r.json())
    assert (await send(ok))[0] == 200
    assert (await send(ok)) == (401, {"error": "The request could not be verified.", "code": "replay"})            # the same proof again
    assert (await send(desktop.proof("GET", "/v1/devices/me", iat=time.time() - 120)))[0] == 401                 # too old
    assert (await send(desktop.proof("GET", "/v1/devices/me", iat=time.time() + 120)))[0] == 401                 # from the future
    assert (await send(desktop.proof("POST", "/v1/devices/me")))[0] in (401, 405)                                # signed for another method
    assert (await send(desktop.proof("GET", "/v1/devices")))[0] == 401                                          # signed for another path
    assert (await send(desktop.proof("GET", "/v1/devices/me", body=b"x"), data=b"y"))[0] == 401                  # body changed in flight
    assert (await send(desktop.proof("GET", "/v1/devices/me", token="a"), auth="b"))[0] == 401                   # token swapped
    assert (await send(desktop.proof("GET", "/v1/devices/me", jti="short")))[0] == 401
    stranger = ec.generate_private_key(ec.SECP256R1())
    assert (await send(desktop.proof("GET", "/v1/devices/me", key=stranger)))[0] == 401                          # claims the desktop's kid, signed by someone else
    assert (await send(desktop.proof("GET", "/v1/devices/me", kid="not-a-device")))[1]["code"] == "device_unknown"
    assert (await send("garbage"))[1]["code"] == "proof_missing"
    none_alg = jose.b64u(b'{"alg":"none","kid":"%s"}' % desktop.kid.encode()) + "." + jose.b64u(b"{}") + "."
    assert (await send(none_alg))[1]["code"] == "proof_missing"
    assert (await send("a." * 3000))[1]["code"] == "proof_missing"
    async with env.http.get(env.url + "/v1/devices/me") as r:
        assert r.status == 401 and (await r.json())["code"] == "proof_missing"


async def test_failures_do_not_say_which_check_failed(shop):
    desktop = shop.desktop
    messages = set()
    for args in ({"iat": 1}, {"htu": "/other"}, {"bh": "x" * 43}, {"jti": "short"}):
        status, body = await desktop.call("GET", "/v1/devices/me", token=None, **args)
        assert status == 401
        messages.add(body["error"])
    assert messages == {"The request could not be verified."}
    events = shop.app[STORE]._all("SELECT kind FROM device_events WHERE kind = 'proof.rejected'")
    assert len(events) >= 4                                                                                      # still visible to operators


# ------------------------------------------------------------------ user sessions bound to a device
async def test_a_session_works_only_on_the_device_it_was_created_on(shop):
    desktop = shop.desktop
    phone, _ = await pair_phone(shop)
    assert (await phone.call("GET", "/v1/devices", token=None))[0] == 401                                       # a device alone has no user rights
    assert (await phone.login("owner1", "wrong-password-xxx"))[1]["code"] == "bad_credentials"
    assert (await phone.login())[0] == 200 and phone.token != desktop.token
    stolen = await phone.call("GET", "/v1/devices", token=desktop.token)                                         # desktop's token on the phone's key
    assert stolen[0] == 401 and stolen[1]["code"] == "user_session_expired"
    assert (await desktop.call("GET", "/v1/devices", token=phone.token))[0] == 401                               # and the other way round
    async with shop.http.get(shop.url + "/v1/devices", headers={"Authorization": f"Bearer {desktop.token}"}) as r:
        assert r.status == 401                                                                                  # a token without any device proof
    assert (await phone.call("GET", "/v1/devices"))[0] == 200
    assert (await phone.call("POST", "/v1/auth/logout", {}))[0] == 200
    assert (await phone.call("GET", "/v1/devices"))[0] == 401


async def test_other_shops_users_cannot_sign_in_on_this_device(shop):
    other_tenant, other_owner_token = await shop.other_tenant("Rival Shop")
    status, body = await shop.desktop.login("owner-rival", PASSWORD)
    assert status == 401 and body["code"] == "bad_credentials"                                                  # right password, wrong shop: the same answer as a wrong password


# ------------------------------------------------------------------ pairing
async def test_pairing_needs_the_code_the_key_and_the_owner(shop):
    desktop = shop.desktop
    phone, started = await pair_phone(shop, approve=False)
    assert len(phone.words.split("-")) == 3
    assert (await phone.call("GET", "/v1/devices/me", token=None))[1]["code"] == "device_pending"               # claimed but not approved: no access
    status, pending = await desktop.call("GET", "/v1/pairing/pending")
    assert status == 200 and pending["items"][0]["verification_words"] == phone.words and pending["items"][0]["status"] == "pending"
    assert (await phone.call("GET", f"/v1/pairing/{phone.pairing_id}", token=None))[1]["status"] == "claimed"
    assert (await phone.call("POST", f"/v1/pairing/{phone.pairing_id}/decision", {"approve": True}, token=None))[0] == 401     # a phone cannot approve itself
    status, decided = await desktop.call("POST", f"/v1/pairing/{phone.pairing_id}/decision", {"approve": True})
    assert status == 200 and decided["status"] == "active"
    assert (await phone.call("GET", "/v1/devices/me", token=None))[0] == 200


async def test_a_copied_pairing_code_or_qr_is_useless(shop):
    desktop = shop.desktop
    status, started = await desktop.call("POST", "/v1/pairing/start", {})
    attacker, phone = FakeDevice(shop, "mobile"), FakeDevice(shop, "mobile")
    claim = lambda who, **extra: who.call("POST", "/v1/pairing/claim", {"pairing_id": started["pairing_id"], "code": started["code"], "jwk": who.jwk, "key_protection": "tpm", **extra}, token=None, embed=True)
    assert (await claim(attacker, code="AAAAAAAA"))[1]["code"] == "pairing_invalid"                           # guessing
    no_proof = await shop.http.post(shop.url + "/v1/pairing/claim", json={"pairing_id": started["pairing_id"], "code": started["code"], "jwk": phone.jwk})
    assert no_proof.status == 401                                                                              # the code alone is not enough
    mismatched = await attacker.call("POST", "/v1/pairing/claim", {"pairing_id": started["pairing_id"], "code": started["code"], "jwk": phone.jwk}, token=None, embed=True)
    assert mismatched[0] == 400                                                                               # a proof from a key that is not the one claimed
    assert (await claim(phone))[0] == 201                                                                    # the real phone, first
    again = await claim(attacker)
    assert again[0] == 400 and again[1]["code"] == "pairing_invalid"                                          # the code is single use, so a leaked QR is dead
    assert (await attacker.call("GET", "/v1/devices/me", token=None))[0] == 401


async def test_five_wrong_codes_burn_the_pairing_even_for_the_right_code(shop):
    desktop = shop.desktop
    status, started = await desktop.call("POST", "/v1/pairing/start", {})
    for _ in range(5):
        guesser = FakeDevice(shop, "mobile")
        assert (await guesser.call("POST", "/v1/pairing/claim", {"pairing_id": started["pairing_id"], "code": "BADCODE0", "jwk": guesser.jwk}, token=None, embed=True))[0] == 400
    phone = FakeDevice(shop, "mobile")
    status, body = await phone.call("POST", "/v1/pairing/claim", {"pairing_id": started["pairing_id"], "code": started["code"], "jwk": phone.jwk}, token=None, embed=True)
    assert status == 400 and body["code"] == "pairing_invalid"


async def test_pairings_expire_and_a_new_one_replaces_the_old(shop, monkeypatch):
    desktop = shop.desktop
    status, first = await desktop.call("POST", "/v1/pairing/start", {})
    status, second = await desktop.call("POST", "/v1/pairing/start", {})
    phone = FakeDevice(shop, "mobile")
    stale = await phone.call("POST", "/v1/pairing/claim", {"pairing_id": first["pairing_id"], "code": first["code"], "jwk": phone.jwk}, token=None, embed=True)
    assert stale[0] == 400                                                                                     # only one live pairing per shop
    shop.app[STORE]._conn.execute("UPDATE device_pairings SET expires_at = ? WHERE id = ?", (time.time() - 1, second["pairing_id"]))
    late = await phone.call("POST", "/v1/pairing/claim", {"pairing_id": second["pairing_id"], "code": second["code"], "jwk": phone.jwk}, token=None, embed=True)
    assert late[0] == 400


async def test_the_owner_can_reject_and_only_a_desktop_can_start_pairing(shop):
    desktop = shop.desktop
    phone, _ = await pair_phone(shop, approve=False)
    status, rejected = await desktop.call("POST", f"/v1/pairing/{phone.pairing_id}/decision", {"approve": False})
    assert status == 200 and rejected["status"] == "revoked"
    assert (await phone.call("GET", "/v1/devices/me", token=None))[1]["code"] == "device_revoked"
    ok_phone, _ = await pair_phone(shop)
    await ok_phone.login()
    assert (await ok_phone.call("POST", "/v1/pairing/start", {}))[1]["code"] == "wrong_device"                  # a phone cannot add phones
    assert (await desktop.call("POST", "/v1/pairing/xyz/decision", {"approve": "yes"}))[0] == 400


async def test_the_phone_limit_comes_from_entitlements(shop):
    tenant = shop.tenant["id"]
    await pair_phone(shop)
    entitlements.set_override(shop.app[STORE], tenant_id=tenant, feature="limit:max_mobile_devices", effect="allow", limit_value=1, reason="plan limit test", set_by="ops")
    status, body = await shop.desktop.call("POST", "/v1/pairing/start", {})
    assert status == 403 and body["code"] == "device_limit"
    entitlements.set_override(shop.app[STORE], tenant_id=tenant, feature="limit:max_mobile_devices", effect="allow", limit_value=2, reason="raised for this shop", set_by="ops", shop_id=shop.shop["id"])
    assert (await shop.desktop.call("POST", "/v1/pairing/start", {}))[0] == 201


# ------------------------------------------------------------------ revocation
async def test_revoking_one_phone_stops_it_at_once_and_leaves_the_others(shop):
    desktop = shop.desktop
    a, _ = await pair_phone(shop, "A")
    b, _ = await pair_phone(shop, "B")
    await a.login()
    await b.login()
    assert (await a.call("GET", "/v1/devices"))[0] == 200
    status, body = await desktop.call("POST", f"/v1/devices/{a.device_id}/revoke", {"reason": "phone lost"})
    assert status == 200 and body["status"] == "revoked"
    assert (await a.call("GET", "/v1/devices"))[1]["code"] == "device_revoked"                                  # its next request fails, session or not
    assert (await b.call("GET", "/v1/devices"))[0] == 200                                                      # the other phone is untouched
    assert (await desktop.call("POST", f"/v1/devices/{a.device_id}/resume", {}))[1]["code"] == "revoked"       # a revoked device never comes back
    assert (await desktop.call("POST", f"/v1/devices/{a.device_id}/revoke", {}))[0] == 409
    assert (await a.call("POST", "/v1/auth/session", {"username": "owner1", "password": PASSWORD}, token=None))[1]["code"] == "device_revoked"
    assert shop.app[STORE]._one("SELECT COUNT(*) AS n FROM device_sessions WHERE device_id = ?", (a.device_id,))["n"] == 0
    actions = [r["action"] for r in shop.app[STORE]._all("SELECT action FROM audit_log")]
    assert "device.revoked" in actions and "device.enroll" in actions and "pairing.approve" in actions


async def test_suspend_and_resume_and_self_protection(shop):
    desktop = shop.desktop
    phone, _ = await pair_phone(shop)
    await phone.login()
    assert (await desktop.call("POST", f"/v1/devices/{phone.device_id}/suspend", {"reason": "checking"}))[1]["status"] == "suspended"
    assert (await phone.call("GET", "/v1/devices", token=phone.token))[1]["code"] == "device_suspended"
    assert (await desktop.call("POST", f"/v1/devices/{phone.device_id}/resume", {}))[1]["status"] == "active"
    assert (await phone.call("GET", "/v1/devices"))[1]["code"] == "user_session_expired"                       # suspension ended the phone's session: sign in again
    assert (await phone.login())[0] == 200
    assert (await phone.call("POST", f"/v1/devices/{desktop.device_id}/revoke", {}))[1]["code"] == "desktop_protected"   # a thief with an unlocked owner phone cannot cut the shop off
    assert (await desktop.call("POST", f"/v1/devices/{desktop.device_id}/revoke", {}))[1]["code"] == "self"


async def test_other_shops_cannot_see_or_touch_these_devices(shop):
    phone, _ = await pair_phone(shop)
    env2 = shop
    other_tenant, other_token = await env2.other_tenant("Rival Shop")
    rival = FakeDevice(env2)
    status, body = await rival.enroll(other_token)
    assert status == 201
    rival.device_id = body["id"]
    assert (await rival.login("owner-rival", PASSWORD))[0] == 200
    assert (await rival.call("POST", f"/v1/devices/{phone.device_id}/revoke", {}))[1]["code"] == "not_found"
    assert [d["id"] for d in (await rival.call("GET", "/v1/devices"))[1]["items"]] == [rival.device_id]


async def test_munshi_operators_can_revoke_a_compromised_device(shop):
    shop.app[STORE].create_user(None, "ops-x", shop.hashed, "staff")
    ops = await shop.login("ops-x")
    phone, _ = await pair_phone(shop)
    status, body = await shop.call("GET", f"/api/admin/tenants/{shop.tenant['id']}/devices", token=ops)
    assert status == 200 and {d["kind"] for d in body["items"]} == {"desktop", "mobile"}
    assert (await shop.call("POST", f"/api/admin/devices/{phone.device_id}/revoke", {"reason": "reported stolen"}, token=ops))[0] == 200
    assert (await phone.call("GET", "/v1/devices/me", token=None))[1]["code"] == "device_revoked"
    assert (await shop.call("POST", f"/api/admin/devices/{phone.device_id}/revoke", {}, token=shop.token))[0] == 403     # a shop owner is not an operator
    last = shop.app[STORE]._one("SELECT detail FROM audit_log WHERE action = 'device.revoked' ORDER BY id DESC")
    assert "operator: reported stolen" in last["detail"]


async def test_a_suspended_shop_loses_its_devices(shop):
    phone, _ = await pair_phone(shop)
    shop.app[STORE].set_tenant_status(shop.tenant["id"], "suspended")
    assert (await phone.call("GET", "/v1/devices/me", token=None))[1]["code"] == "device_revoked"
    assert (await shop.desktop.call("GET", "/v1/devices/me", token=None))[0] == 401


async def test_attestation_can_be_required_by_the_server(make_env):
    env = await make_env(FakeLLM())
    env.app[DEVICES].attestation = "required"
    device = FakeDevice(env)
    status, body = await device.enroll(env.token, key_protection="software")
    assert status == 403 and body["code"] == "attestation_required"
    assert (await FakeDevice(env).enroll(env.token, key_protection="tpm"))[0] == 201


def test_verification_words_are_stable_pronounceable_and_differ():
    from munshi_cloud.devices.service import verification_words

    first = verification_words("thumb-a")
    assert first == verification_words("thumb-a") and first != verification_words("thumb-b")
    assert all(len(w) == 4 and w[0] in "bdfgjklmnprstvzh" and w[1] in "aeou" for w in first.split("-"))


# ------------------------------------------------------------------ entitlements (what operators control; billing will use the same mechanism)
async def test_everything_is_allowed_by_default_and_operators_can_turn_things_off(make_env):
    env = await make_env(FakeLLM())
    env.app[STORE].create_user(None, "ops-y", env.hashed, "staff")
    ops = await env.login("ops-y")
    assert (await env.ask("sales today"))[0] == 200
    tenant = env.tenant["id"]
    status, row = await env.call("POST", f"/api/admin/tenants/{tenant}/entitlements", {"feature": "ask", "effect": "deny", "reason": "invoice unpaid for 60 days"}, token=ops)
    assert status == 201
    status, body = await env.ask("sales today")
    assert status == 403 and body["code"] == "feature_disabled" and "turned off" in body["error"] and "unpaid" not in body["error"]       # the shop is not shown the internal reason
    assert (await env.call("GET", "/api/me"))[0] == 200                                                          # other things keep working
    status, listing = await env.call("GET", f"/api/admin/tenants/{tenant}/entitlements", token=ops)
    assert listing["effective"]["features"]["ask"] is False and listing["effective"]["features"]["voice"] is True and len(listing["overrides"]) == 1
    assert (await env.call("POST", f"/api/admin/tenants/{tenant}/entitlements/{row['id']}/delete", {}, token=ops))[0] == 200
    assert (await env.ask("sales today"))[0] == 200
    for bad in ({"feature": "teleport", "effect": "deny", "reason": "long enough"}, {"feature": "ask", "effect": "maybe", "reason": "long enough"}, {"feature": "ask", "effect": "deny", "reason": "no"},
                {"feature": "limit:max_mobile_devices", "effect": "allow", "limit_value": -1, "reason": "long enough"}, {"feature": "ask", "effect": "deny", "reason": "long enough", "shop_id": "not-mine"}):
        assert (await env.call("POST", f"/api/admin/tenants/{tenant}/entitlements", bad, token=ops))[0] == 400
    assert (await env.call("POST", f"/api/admin/tenants/{tenant}/entitlements", {"feature": "ask", "effect": "deny", "reason": "long enough"}))[0] == 403    # shop owners cannot restrict themselves... or others
    actions = [r["action"] for r in env.app[STORE]._all("SELECT action FROM audit_log")]
    assert "entitlement.set" in actions and "entitlement.clear" in actions


def test_entitlement_precedence_expiry_and_scope(tmp_path):
    from munshi_cloud.store import Store

    store = Store(str(tmp_path / "e.sqlite"))
    entitlements.install(store)
    store.extend("CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, tenant_id TEXT, shop_id TEXT);")
    tenant = store.create_tenant("T")
    shop1, shop2 = store.create_shop(tenant["id"], "One"), store.create_shop(tenant["id"], "Two")
    set_ = lambda **kw: entitlements.set_override(store, tenant_id=tenant["id"], set_by="ops", reason="test reason", **kw)
    allowed = lambda feature, shop=None, device=None: entitlements.allowed(store, feature, tenant["id"], shop, device)
    assert allowed("whatsapp") and not allowed("not-a-feature")
    set_(feature="whatsapp", effect="deny")                                                           # whole tenant off
    assert not allowed("whatsapp") and not allowed("whatsapp", shop1["id"])
    set_(feature="whatsapp", effect="allow", shop_id=shop1["id"])                                     # one shop back on: the more specific level wins
    assert allowed("whatsapp", shop1["id"]) and not allowed("whatsapp", shop2["id"])
    set_(feature="whatsapp", effect="deny", shop_id=shop1["id"])                                      # same level: deny beats allow
    assert not allowed("whatsapp", shop1["id"])
    row = set_(feature="reports", effect="deny", ends_at=time.time() + 3600)
    assert not allowed("reports")
    store._conn.execute("UPDATE entitlement_overrides SET ends_at = ? WHERE id = ?", (time.time() - 1, row["id"]))
    assert allowed("reports")                                                                          # expired overrides stop applying by themselves
    with pytest.raises(entitlements.EntitlementError):
        set_(feature="reports", effect="deny", ends_at=time.time() - 5)
    assert entitlements.limit(store, "max_mobile_devices", tenant["id"]) == 5
    set_(feature="limit:max_mobile_devices", effect="allow", limit_value=0)
    assert entitlements.limit(store, "max_mobile_devices", tenant["id"]) == 0

"""Accounts belong to the Munshi server (munshi-core). A shop computer signs people in through it and never keeps a password.

The real thing: a cloud app on one port, a real shop server (hub) on another with --auth-url pointing at it.
"""


import aiohttp
import pytest
from aiohttp.test_utils import TestServer
from conftest import FakeLLM
from munshi_cloud import cloudauth
from munshi_cloud.api import STORE
from munshi_cloud.app import Settings, create_app
from munshi_cloud.hub.run import start
from munshi_cloud.security import hash_password, verify_password

PASSWORD = "a-long-account-password"


class World:
    """The Munshi server and one shop computer pointed at it."""

    async def setup(self, tmp_path, auth_url=None):
        self.cloud_app = create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud"), llm=FakeLLM())
        self.cloud = TestServer(self.cloud_app)
        await self.cloud.start_server()
        self.cloud_url = str(self.cloud.make_url("")).rstrip("/")
        self.cloud_store = self.cloud_app[STORE]
        self.hub = await start(tmp_path / "hub", lan=False, auth_url=auth_url or self.cloud_url)
        self.hub_url = f"http://127.0.0.1:{self.hub.local_port}"
        self.hub_store = self.hub.app[STORE]
        self.http = aiohttp.ClientSession()
        return self

    async def close(self):
        await self.http.close()
        await self.hub.stop()
        await self.cloud.close()

    async def call(self, base, method, path, body=None, token=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with self.http.request(method, base + path, json=body, headers=headers) as r:
            return r.status, await r.json(content_type=None)

    def hub_call(self, *args, **kwargs):
        return self.call(self.hub_url, *args, **kwargs)

    def cloud_call(self, *args, **kwargs):
        return self.call(self.cloud_url, *args, **kwargs)


@pytest.fixture
async def world(tmp_path):
    w = await World().setup(tmp_path)
    yield w
    await w.close()


async def test_the_cloud_tells_a_shop_computer_who_just_signed_in(world):
    status, body = await world.cloud_call("POST", "/api/auth/signup", {"username": "cloudowner", "password": PASSWORD, "shop_name": "Noor Medical", "phone": "03001234567"})
    assert status == 201
    account = body["account"]
    assert account["tenant_id"] == body["tenant_id"] and account["shop_id"] == body["shop_id"] and account["shop_name"] == "Noor Medical" and account["phone"] == "03001234567"
    status, body = await world.cloud_call("POST", "/api/auth/login", {"username": "cloudowner", "password": PASSWORD})
    assert status == 200 and body["account"]["user_id"] == account["user_id"]
    staff = world.cloud_store.create_user(None, "ops-ca", hash_password(PASSWORD), "staff")
    status, body = await world.cloud_call("POST", "/api/auth/login", {"username": "ops-ca", "password": PASSWORD})
    assert status == 200 and body["account"] is None and staff["id"]               # an operator has no shop


async def test_signing_up_on_the_shop_computer_creates_the_account_on_the_server_only(world):
    status, body = await world.hub_call("POST", "/api/auth/signup", {"username": "shopper", "password": PASSWORD, "shop_name": "Hub Shop", "phone": "03111111111"})
    assert status == 201, body
    cloud_user = world.cloud_store.user_by_username("shopper")
    assert cloud_user and verify_password(PASSWORD, cloud_user["password_hash"])           # the password is on the server, hashed there
    local_user = world.hub_store.user_by_username("shopper")
    assert local_user["id"] == cloud_user["id"] and local_user["tenant_id"] == cloud_user["tenant_id"]     # the server's own ids
    assert local_user["password_hash"] == cloudauth.NOT_A_PASSWORD
    assert not verify_password(PASSWORD, local_user["password_hash"]) and not verify_password("", local_user["password_hash"])
    # the computer was set up for the shop and registered as its desktop, so phones can be paired
    assert world.hub_store._one("SELECT id FROM devices WHERE kind = 'desktop' AND status = 'active'")
    status, me = await world.hub_call("GET", "/api/me", token=body["token"])
    assert status == 200 and me["username"] == "shopper" and me["server_role"] == "hub"


async def test_logging_in_on_the_shop_computer_is_decided_by_the_server(world):
    status, _ = await world.cloud_call("POST", "/api/auth/signup", {"username": "maker", "password": PASSWORD, "shop_name": "S"})
    assert status == 201
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "maker", "password": PASSWORD})
    assert status == 200 and body["user"] == {"username": "maker", "role": "owner"}
    assert (await world.hub_call("GET", "/api/me", token=body["token"]))[0] == 200
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "maker", "password": "wrong-wrong-wrong"})
    assert status == 401 and body["error"] == "Wrong username or password."
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "nobody-here", "password": PASSWORD})
    assert status == 401 and body["error"] == "Wrong username or password."


async def test_a_password_changed_or_an_account_switched_off_on_the_server_applies_here_at_the_next_sign_in(world):
    await world.cloud_call("POST", "/api/auth/signup", {"username": "changer", "password": PASSWORD, "shop_name": "S"})
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "changer", "password": PASSWORD}))[0] == 200
    user = world.cloud_store.user_by_username("changer")
    with world.cloud_store._tx() as c:
        c.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password("a-brand-new-password"), user["id"]))
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "changer", "password": PASSWORD}))[0] == 401           # the old one is dead here too
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "changer", "password": "a-brand-new-password"}))[0] == 200
    with world.cloud_store._tx() as c:
        c.execute("UPDATE users SET active = 0 WHERE id = ?", (user["id"],))
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "changer", "password": "a-brand-new-password"}))[0] == 401


async def test_the_shop_computers_session_lasts_a_day_and_the_servers_own_session_is_ended_at_once(world):
    await world.cloud_call("POST", "/api/auth/signup", {"username": "timer", "password": PASSWORD, "shop_name": "S"})      # (this call leaves one session on the server)
    cloud_user = world.cloud_store.user_by_username("timer")
    before = len(world.cloud_store._all("SELECT 1 AS x FROM sessions WHERE user_id = ? AND revoked = 0", (cloud_user["id"],)))
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "timer", "password": PASSWORD})
    assert status == 200
    row = world.hub_store._one("SELECT created_at, expires_at FROM sessions ORDER BY created_at DESC LIMIT 1")
    assert round(row["expires_at"] - row["created_at"]) == cloudauth.SESSION_TTL_S == 24 * 3600
    live = world.cloud_store._all("SELECT 1 AS x FROM sessions WHERE user_id = ? AND revoked = 0", (cloud_user["id"],))
    assert len(live) == before                                                                 # the shop computer left no token behind on the server


async def test_munshis_own_staff_cannot_sign_in_to_a_shop_computer(world):
    world.cloud_store.create_user(None, "operator-x", hash_password(PASSWORD), "staff")
    world.cloud_store.create_user(None, "boss-x", hash_password(PASSWORD), "admin")
    for name in ("operator-x", "boss-x"):
        status, body = await world.hub_call("POST", "/api/auth/login", {"username": name, "password": PASSWORD})
        assert status == 401 and body["error"] == "Wrong username or password.", name
        assert world.hub_store.user_by_username(name) is None
        assert world.cloud_store._all("SELECT 1 AS x FROM sessions WHERE user_id = ? AND revoked = 0", (world.cloud_store.user_by_username(name)["id"],)) == []


async def test_one_shop_computer_serves_one_shop(world):
    await world.cloud_call("POST", "/api/auth/signup", {"username": "first-shop", "password": PASSWORD, "shop_name": "First"})
    await world.cloud_call("POST", "/api/auth/signup", {"username": "second-shop", "password": PASSWORD, "shop_name": "Second"})
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "first-shop", "password": PASSWORD}))[0] == 200
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "second-shop", "password": PASSWORD})
    assert status == 403 and "another shop" in body["error"]
    assert world.hub_store.user_by_username("second-shop") is None


async def test_a_second_person_of_the_same_shop_signs_in_too(world):
    status, body = await world.cloud_call("POST", "/api/auth/signup", {"username": "boss-shop", "password": PASSWORD, "shop_name": "Same"})
    tenant_id = body["tenant_id"]
    world.cloud_store.create_user(tenant_id, "clerk-shop", hash_password(PASSWORD), "salesman")
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "boss-shop", "password": PASSWORD}))[0] == 200
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "clerk-shop", "password": PASSWORD})
    assert status == 200 and body["user"]["role"] == "salesman"


async def test_the_shop_computer_creates_no_account_of_its_own(world):
    status, body = await world.hub_call("POST", "/local/setup", {"business": "X", "username": "localowner", "password": PASSWORD},
                                        token=world.hub.state.secret)
    assert status == 410 and "Accounts are created on Munshi" in body["error"]
    assert world.hub_store.user_by_username("localowner") is None
    await world.cloud_call("POST", "/api/auth/signup", {"username": "viaserver", "password": PASSWORD, "shop_name": "S"})
    await world.hub_call("POST", "/api/auth/login", {"username": "viaserver", "password": PASSWORD})
    hashes = [r["password_hash"] for r in world.hub_store._all("SELECT password_hash FROM users")]
    assert hashes and all(h == cloudauth.NOT_A_PASSWORD for h in hashes)                         # not one real password hash in the whole local database


async def test_when_the_server_cannot_be_reached_the_message_says_so(tmp_path):
    w = await World().setup(tmp_path, auth_url="http://127.0.0.1:9")                              # nothing listens there
    try:
        status, body = await w.hub_call("POST", "/api/auth/login", {"username": "anyone", "password": PASSWORD})
        assert status == 503 and "could not reach the server" in body["error"]
        status, body = await w.hub_call("POST", "/api/auth/signup", {"username": "anyone", "password": PASSWORD, "shop_name": "S"})
        assert status == 503 and "could not reach the server" in body["error"]
        assert w.hub_store._all("SELECT 1 AS x FROM users") == []
    finally:
        await w.close()


async def test_a_shop_computer_without_a_server_address_still_keeps_its_own_accounts_for_development(tmp_path):
    hub = await start(tmp_path / "hub", lan=False)                                                # no auth_url
    try:
        async with aiohttp.ClientSession() as http:
            headers = {"Authorization": f"Bearer {hub.state.secret}", "Origin": "http://tauri.localhost"}
            async with http.post(f"http://127.0.0.1:{hub.local_port}/local/setup", json={"business": "Dev", "username": "devowner", "password": PASSWORD}, headers=headers) as r:
                assert r.status == 201
        assert hub.app[STORE].user_by_username("devowner")
    finally:
        await hub.stop()


async def test_a_shop_left_by_an_older_version_is_explained_not_silently_replaced(world):
    """Before accounts moved to the server, a shop computer made its own owner with a real password. That shop is not the server's shop."""
    old = world.hub_store.create_tenant("Old local shop")
    world.hub_store.create_shop(old["id"], "Old local shop")
    world.hub_store.create_user(old["id"], "legacy-owner", hash_password(PASSWORD), "owner")
    await world.cloud_call("POST", "/api/auth/signup", {"username": "newcomer", "password": PASSWORD, "shop_name": "New"})
    status, body = await world.hub_call("POST", "/api/auth/login", {"username": "newcomer", "password": PASSWORD})
    assert status == 403 and "older version" in body["error"] and "-Fresh" in body["error"]
    assert world.hub_store.user_by_username("newcomer") is None


# ---------------------------------------------------------------------------- the link to the AI proxy is made by the app, not by the user
async def test_a_new_owner_is_linked_to_the_ai_proxy_by_the_signup_itself(world):
    from munshi_cloud.hub.pos import LINK

    link = world.hub.app[LINK]
    assert not link.linked
    status, body = await world.hub_call("POST", "/api/auth/signup", {"username": "autolink", "password": PASSWORD, "shop_name": "Auto Shop"})
    assert status == 201
    assert link.linked and link.data["cloud_url"] == world.cloud_url and link.data["shop_name"] == "Auto Shop"
    agent = world.cloud_store._one("SELECT a.id, a.status FROM agents a JOIN shops s ON s.id = a.shop_id WHERE s.name = 'Auto Shop'")
    assert agent and agent["id"] == link.data["agent_id"] and agent["status"] == "active"           # the server knows this computer, as the owner's
    status, shown = await world.hub_call("GET", "/api/pos/link", token=body["token"])
    assert status == 200 and shown["linked"] is True
    # and the server accepts this computer at the AI proxy (the model itself is not configured in the tests, so that is the answer; it is not a refusal)
    headers = {"X-Munshi-Agent": link.data["agent_id"], "Authorization": f"Bearer {link.data['token']}"}
    async with world.http.post(world.cloud_url + "/api/agent/chat", json={"messages": [{"role": "user", "content": "hello"}]}, headers=headers) as r:
        assert r.status == 403 and (await r.json())["code"] == "ai_not_approved"        # recognised, but AI is off until an admin approves the shop
    from munshi_cloud import entitlements

    tenant = world.cloud_store._one("SELECT s.tenant_id FROM agents a JOIN shops s ON s.id = a.shop_id WHERE a.id = ?", (link.data["agent_id"],))["tenant_id"]
    entitlements.approve_ai(world.cloud_store, tenant, "test-admin")
    async with world.http.post(world.cloud_url + "/api/agent/chat", json={"messages": [{"role": "user", "content": "hello"}]}, headers=headers) as r:
        assert r.status not in (401, 403), await r.text()


async def test_the_link_is_made_once_and_the_next_sign_in_does_not_ask_the_server_for_another_code(world):
    await world.hub_call("POST", "/api/auth/signup", {"username": "once", "password": PASSWORD, "shop_name": "Once"})
    codes = len(world.cloud_store._all("SELECT 1 AS x FROM enrollment_codes"))
    for _ in range(2):
        assert (await world.hub_call("POST", "/api/auth/login", {"username": "once", "password": PASSWORD}))[0] == 200
    assert len(world.cloud_store._all("SELECT 1 AS x FROM enrollment_codes")) == codes


async def test_only_the_owner_links_the_computer(world):
    from munshi_cloud.hub.pos import LINK

    status, body = await world.cloud_call("POST", "/api/auth/signup", {"username": "bossman", "password": PASSWORD, "shop_name": "Team Shop"})
    world.cloud_store.create_user(body["tenant_id"], "clerkman", hash_password(PASSWORD), "salesman")
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "clerkman", "password": PASSWORD}))[0] == 200
    assert not world.hub.app[LINK].linked                                                       # a salesman cannot link the shop's computer
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "bossman", "password": PASSWORD}))[0] == 200
    assert world.hub.app[LINK].linked


async def test_signing_in_still_works_when_the_link_cannot_be_made_and_is_retried_next_time(world, monkeypatch):
    from munshi_cloud.hub.pos import LINK

    await world.cloud_call("POST", "/api/auth/signup", {"username": "retry", "password": PASSWORD, "shop_name": "Retry"})
    real = cloudauth.CloudAuth._link_agent

    async def broken(self, app, who):
        raise RuntimeError("the server was busy")

    monkeypatch.setattr(cloudauth.CloudAuth, "_link_agent", broken)
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "retry", "password": PASSWORD}))[0] == 200
    assert not world.hub.app[LINK].linked
    monkeypatch.setattr(cloudauth.CloudAuth, "_link_agent", real)
    assert (await world.hub_call("POST", "/api/auth/login", {"username": "retry", "password": PASSWORD}))[0] == 200
    assert world.hub.app[LINK].linked

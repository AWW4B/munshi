"""Tests for self-service signup (POST /api/auth/signup) and admin account management."""

from __future__ import annotations

import pytest

from conftest import FakeLLM
from harness import make_env  # noqa: F401
from munshi_cloud.api import STORE, LIMITER
from munshi_cloud.app import Settings, create_app


# ---------------------------------------------------------------------------
# POST /api/auth/signup (cloud role only)
# ---------------------------------------------------------------------------

@pytest.fixture
async def cloud_app(tmp_path):
    from aiohttp.test_utils import TestServer
    import aiohttp

    llm = FakeLLM()
    app = create_app(Settings(db_path=str(tmp_path / "cloud_test.sqlite"), role="cloud"), llm=llm)
    server = TestServer(app)
    await server.start_server()
    client = aiohttp.ClientSession()
    base = str(server.make_url("")).rstrip("/")

    class Ctx:
        def __init__(self):
            self.app = app
            self.store = app[STORE]
            self.base = base
            self.client = client

        async def signup(self, body):
            async with self.client.post(self.base + "/api/auth/signup", json=body) as r:
                return r.status, await r.json()

    ctx = Ctx()
    yield ctx
    await client.close()
    await server.close()


async def test_signup_creates_tenant_and_owner_on_trial_plan(cloud_app):
    status, body = await cloud_app.signup({
        "username": "newowner",
        "password": "owner-password-123",
        "shop_name": "New Shop Pharmacy",
        "phone": "03001234567",
    })
    assert status == 201, body
    assert body["username"] == "newowner"
    assert body["role"] == "owner"
    assert body["shop_name"] == "New Shop Pharmacy"
    assert "token" in body and len(body["token"]) > 0

    # Verify store records
    tenant = cloud_app.store.get_tenant(body["tenant_id"])
    assert tenant is not None
    assert tenant["plan"] == "pilot"
    assert tenant["monthly_query_quota"] == 50
    assert tenant["status"] == "active"

    user = cloud_app.store.user_by_username("newowner")
    assert user is not None
    assert user["role"] == "owner"
    assert user["tenant_id"] == tenant["id"]

    # Verify audit
    audits = cloud_app.store.audit_entries(10)
    assert any(a["action"] == "auth.signup" for a in audits)


async def test_signup_rejects_duplicate_username(cloud_app):
    await cloud_app.signup({
        "username": "existinguser",
        "password": "password-123",
        "shop_name": "Shop A",
    })
    status, body = await cloud_app.signup({
        "username": "existinguser",
        "password": "password-456",
        "shop_name": "Shop B",
    })
    assert status == 409
    assert "already taken" in body["error"].lower()


async def test_signup_validates_input(cloud_app):
    # Short username
    status, body = await cloud_app.signup({
        "username": "ab",
        "password": "password-123",
        "shop_name": "Shop",
    })
    assert status == 400

    # Short password
    status, body = await cloud_app.signup({
        "username": "validname",
        "password": "short",
        "shop_name": "Shop",
    })
    assert status == 400

    # Missing shop name
    status, body = await cloud_app.signup({
        "username": "validname2",
        "password": "password-123",
        "shop_name": "",
    })
    assert status == 400


async def test_signup_rate_limited(cloud_app):
    for _ in range(5):
        await cloud_app.app[LIMITER].allow("signup:127.0.0.1", 5, 3600)
    status, body = await cloud_app.signup({
        "username": "ratelimited",
        "password": "password-123",
        "shop_name": "Shop",
    })
    assert status == 429


# ---------------------------------------------------------------------------
# Admin staff management API
# ---------------------------------------------------------------------------

@pytest.fixture
async def admin_desk(make_env):
    env = await make_env(FakeLLM())
    store = env.app[STORE]
    store.create_user(None, "admin_user", env.hashed, "admin")
    store.create_user(None, "staff_user", env.hashed, "staff")
    env.admin_token = await env.login("admin_user")
    env.staff_token = await env.login("staff_user")
    return env


async def test_admin_can_list_and_create_staff(admin_desk):
    # List staff
    status, body = await admin_desk.call("GET", "/api/admin/staff", token=admin_desk.admin_token)
    assert status == 200
    usernames = {u["username"] for u in body["items"]}
    assert "admin_user" in usernames
    assert "staff_user" in usernames

    # Create new staff
    status, body = await admin_desk.call("POST", "/api/admin/staff", {
        "username": "new_operator",
        "password": "secure-password-123",
        "role": "staff",
    }, token=admin_desk.admin_token)
    assert status == 201
    assert body["username"] == "new_operator"
    assert body["role"] == "staff"

    # Verify user exists and can log in
    tok = await admin_desk.login("new_operator", "secure-password-123")
    assert tok is not None


async def test_admin_can_toggle_staff_active(admin_desk):
    target = admin_desk.app[STORE].user_by_username("staff_user")
    # Deactivate
    status, body = await admin_desk.call("POST", f"/api/admin/staff/{target['id']}/active", {"active": False}, token=admin_desk.admin_token)
    assert status == 200 and body["active"] is False

    # Deactivated staff cannot login
    s, _ = await admin_desk.call("POST", "/api/auth/login", {"username": "staff_user", "password": "owner-password-123"}, token="")
    assert s == 401

    # Reactivate
    status, body = await admin_desk.call("POST", f"/api/admin/staff/{target['id']}/active", {"active": True}, token=admin_desk.admin_token)
    assert status == 200 and body["active"] is True


async def test_staff_cannot_create_or_manage_staff(admin_desk):
    # Staff cannot list staff
    status, _ = await admin_desk.call("GET", "/api/admin/staff", token=admin_desk.staff_token)
    assert status == 403

    # Staff cannot create staff
    status, _ = await admin_desk.call("POST", "/api/admin/staff", {
        "username": "forbidden",
        "password": "password-123",
    }, token=admin_desk.staff_token)
    assert status == 403


async def test_admin_cannot_deactivate_self(admin_desk):
    me = admin_desk.app[STORE].user_by_username("admin_user")
    status, body = await admin_desk.call("POST", f"/api/admin/staff/{me['id']}/active", {"active": False}, token=admin_desk.admin_token)
    assert status == 400


# ---------------------------------------------------------------------------
# create-admin CLI tests
# ---------------------------------------------------------------------------

def test_create_admin_cli(tmp_path, monkeypatch):
    import munshi_cloud.__main__ as cli

    db_path = str(tmp_path / "cli_test.sqlite")
    monkeypatch.setenv("MUNSHI_DB_PATH", db_path)
    monkeypatch.setenv("MUNSHI_ENV", "development")
    monkeypatch.setattr("getpass.getpass", lambda prompt: "admin-pass-123")

    ret = cli.main(["create-admin", "--username", "sysadmin"])
    assert ret == 0

    store = cli.Store(db_path)
    user = store.user_by_username("sysadmin")
    assert user is not None
    assert user["role"] == "admin"



# ---------------------------------------------------------------------------
# An admin is an operator too: every operator screen works for staff AND admin, and never for a shop user
# ---------------------------------------------------------------------------

OPERATOR_GETS = ("/api/admin/support", "/api/admin/tenants/{tenant}/devices", "/api/admin/tenants/{tenant}/entitlements",
                 "/api/admin/tenants", "/api/admin/agents", "/api/admin/audit")


@pytest.mark.parametrize("path", OPERATOR_GETS)
async def test_staff_and_admin_can_both_use_the_operator_routes_and_a_shop_owner_cannot(admin_desk, path):
    url = path.format(tenant=admin_desk.tenant["id"])
    assert (await admin_desk.call("GET", url, token=admin_desk.staff_token))[0] == 200, "staff"
    assert (await admin_desk.call("GET", url, token=admin_desk.admin_token))[0] == 200, "admin"
    assert (await admin_desk.call("GET", url))[0] == 403, "the shop owner"
    assert (await admin_desk.call("GET", url, token=""))[0] == 401, "no login"


async def test_admin_can_manage_devices_and_support_requests_like_staff(admin_desk):
    tenant = admin_desk.tenant["id"]
    status, _ = await admin_desk.call("POST", f"/api/admin/tenants/{tenant}/entitlements", {"feature": "ask", "enabled": True}, token=admin_desk.admin_token)
    assert status != 403, "admin must pass the role check on the entitlement routes (a 400 for a bad body is fine)"
    status, _ = await admin_desk.call("POST", "/api/admin/devices/nonexistent/suspend", {}, token=admin_desk.admin_token)
    assert status in (400, 404), "admin passes the role check; the device does not exist"
    status, _ = await admin_desk.call("POST", "/api/admin/support/nonexistent", {"status": "closed"}, token=admin_desk.admin_token)
    assert status in (400, 404), "admin passes the role check; the request does not exist"


async def test_staff_management_stays_admin_only(admin_desk):
    for method, path in (("GET", "/api/admin/staff"), ("POST", "/api/admin/staff")):
        assert (await admin_desk.call(method, path, {} if method == "POST" else None, token=admin_desk.staff_token))[0] == 403
        assert (await admin_desk.call(method, path, {} if method == "POST" else None, token=admin_desk.admin_token))[0] != 403


def test_the_console_accepts_both_operator_roles_and_refuses_everyone_else():
    """admin/main.js once ran `me.role !== "staff"` and sent a signed-in admin back to the login. The role list is now one constant, used by the
    login (which refuses and never stores a token for anyone else) and by the stale-token check at start-up."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "munshi_cloud" / "static" / "admin" / "main.js").read_text(encoding="utf-8")
    assert 'const OPERATOR_ROLES = ["staff", "admin"];' in source
    assert "allowedRoles: OPERATOR_ROLES" in source
    assert re.search(r"if \(!OPERATOR_ROLES\.includes\(me\.role\)\) \{ await api\.logout\(\);", source)


async def test_a_shop_user_on_the_cloud_role_can_log_in_and_load_their_profile(cloud_app):
    """GET /api/me read the PIN and the shop's settings from tables that exist only on a shop computer, so on the cloud it answered 500 and the
    app signed every shop user out the moment they logged in."""
    status, _ = await cloud_app.signup({"username": "cloudowner", "password": "password-123456", "shop_name": "Cloud Shop"})
    assert status == 201
    async with cloud_app.client.post(cloud_app.base + "/api/auth/login", json={"username": "cloudowner", "password": "password-123456"}) as r:
        token = (await r.json())["token"]
    async with cloud_app.client.get(cloud_app.base + "/api/me", headers={"Authorization": f"Bearer {token}"}) as r:
        body = await r.json()
        assert r.status == 200, body
    assert body["username"] == "cloudowner" and body["role"] == "owner" and body["server_role"] == "cloud"
    assert body["pin_set"] is False and body["language"] == "auto"


async def test_staff_can_read_the_ai_request_log_without_the_questions(make_env):
    env = await make_env(FakeLLM())
    assert (await env.ask("sales today"))[0] == 200
    env.add_user("staff1", "staff")
    staff = await env.login("staff1")
    status, out = await env.call("GET", "/api/admin/requests?status=all", token=staff)
    assert status == 200 and out["count"] >= 1
    row = out["requests"][0]
    assert row["tenant"] == "Bilal Medical" and row["status"] and "query" not in row and "output" not in row and "tenant_id" not in row
    assert (await env.call("GET", "/api/admin/requests?status=problems", token=staff))[0] == 200
    assert (await env.call("GET", "/api/admin/requests?status=bogus", token=staff))[0] == 400
    assert (await env.call("GET", "/api/admin/requests"))[0] == 403          # the shop owner is not staff

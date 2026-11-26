"""Who may use the staff console's API. Every /api/admin/* route is for operators (staff, admin) and never for a shop's own users."""

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import TENANT_ROLES, STORE
from munshi_cloud.app import Settings, create_app

OPERATORS = {"staff", "admin"}


def admin_routes(app):
    seen = {}
    for route in app.router.routes():
        path = getattr(route.resource, "canonical", "")
        if path.startswith("/api/admin") and route.method not in ("HEAD", "OPTIONS"):
            seen[(route.method, path)] = getattr(route.handler, "required_roles", None)
    return seen


@pytest.mark.parametrize("role", ["cloud", "hub"])
def test_every_admin_route_declares_a_role_rule_and_it_is_operators_only(tmp_path, role):
    app = create_app(Settings(db_path=str(tmp_path / "a.sqlite"), role=role), llm=FakeLLM())
    routes = admin_routes(app)
    assert len(routes) >= 25, "the admin API was found"
    missing = [key for key, roles in routes.items() if not roles]
    assert not missing, f"no declared access rule: {missing}"
    wrong = {key: roles for key, roles in routes.items() if not set(roles) <= OPERATORS}
    assert not wrong, f"a shop role can reach an operator route: {wrong}"
    expected = {("GET", "/api/admin/staff"), ("POST", "/api/admin/staff"), ("POST", "/api/admin/staff/{user_id}/active")}
    if role == "cloud":         # AI access is decided on the Munshi server only
        expected |= {("POST", "/api/admin/access-requests/{request_id}/approve"), ("POST", "/api/admin/access-requests/{request_id}/deny"), ("POST", "/api/admin/access/{tenant_id}/revoke")}
    assert {k for k, v in routes.items() if set(v) == {"admin"}} == expected


async def test_no_shop_account_can_call_any_admin_route_and_an_anonymous_caller_gets_401(make_env):
    env = await make_env(FakeLLM())
    store = env.app[STORE]
    tokens = {}
    for role in TENANT_ROLES:
        store.create_user(env.tenant["id"], f"{role}-x", env.hashed, role)
        tokens[role] = await env.login(f"{role}-x")
    routes = admin_routes(env.app)
    assert routes
    for (method, path), _ in sorted(routes.items()):
        url = path.replace("{tenant_id}", env.tenant["id"]).replace("{shop_id}", "s").replace("{user_id}", "u").replace("{agent_id}", "a") \
                  .replace("{device_id}", "d").replace("{request_id}", "r").replace("{override_id}", "o")
        body = {} if method == "POST" else None
        for role, token in tokens.items():
            status, _ = await env.call(method, url, body, token=token)
            assert status == 403, f"{role} got {status} from {method} {path}"
        status, _ = await env.call(method, url, body, token="")
        assert status == 401, f"anonymous got {status} from {method} {path}"


async def test_a_shop_owner_logging_in_gets_a_working_token_so_the_refusal_is_the_consoles_job_and_the_routes_hold_the_line(make_env):
    """The login endpoint is shared with the shop app, so it does issue a token to an owner. What keeps that token out of the operator API is the role check
    on every /api/admin route (the test above), and what keeps it out of the console is the client-side gate (tests/js/login-gate.test.mjs)."""
    env = await make_env(FakeLLM())
    status, body = await env.call("POST", "/api/auth/login", {"username": "owner1", "password": "owner-password-123"}, token="")
    assert status == 200 and body["user"]["role"] == "owner"
    assert (await env.call("GET", "/api/admin/overview", token=body["token"]))[0] == 403

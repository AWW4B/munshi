"""Route inventory (product plan M0.6, docs/product-plan/06_SECURITY.md section 9).

Every route the application registers must either declare who may call it (`required_roles`, set by the `requires`/`endpoint`
decorators) or appear in PUBLIC below with the reason it needs no login. A new route that does neither fails this test, so access
control can never be forgotten by omission. For every protected route the test then calls it with no token (expects 401), and with
each role that is NOT allowed (expects 403), before any handler code runs.
"""

import re

from aiohttp import web
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import STORE

# route -> why it needs no user login. Anything added here is a deliberate, reviewable decision.
PUBLIC = {
    "POST /api/auth/login": "creates a session; rate limited and locks out",
    "POST /api/auth/signup": "self-service tenant registration on trial plan; rate limited per IP",
    "POST /v1/devices/enroll": "owner session plus a signed proof of possession of the key being registered; rate limited",
    "POST /v1/pairing/claim": "single-use pairing code plus a signed proof of possession of the key; rate limited and burns after 5 wrong codes",
    "POST /api/team/join": "redeems a single-use invitation code; rate limited per IP",
    "POST /api/auth/link/claim": "redeems a single-use, five-minute quick-login code (256 random bits, stored hashed); rate limited per IP",
    "GET /healthz": "returns status only",
    "GET /": "public website home page",
    "GET /ur": "public website, Urdu", "GET /ur/": "public website, Urdu",
    "GET /download": "public page", "GET /help": "public page", "GET /privacy": "public page", "GET /terms": "public page", "GET /team": "permanent redirect to /admin/ (old address)",
    "GET /features": "permanent redirect (old address)", "GET /apps": "permanent redirect (old address)", "GET /app-desktop": "permanent redirect (old address)", "GET /app-mobile": "permanent redirect (old address)", "GET /app-connector": "permanent redirect (old address)", "GET /app-shopapp": "permanent redirect (old address)", "GET /downloads": "permanent redirect (old address)", "GET /updates": "permanent redirect (old address)", "GET /docs": "permanent redirect (old address)", "GET /docs-install": "permanent redirect (old address)", "GET /docs-pair": "permanent redirect (old address)", "GET /docs-pos": "permanent redirect (old address)", "GET /docs-records": "permanent redirect (old address)", "GET /docs-access": "permanent redirect (old address)", "GET /docs-help": "permanent redirect (old address)", "GET /integrations": "permanent redirect (old address)", "GET /support": "permanent redirect (old address)",
    "GET /ur/download": "public page", "GET /ur/help": "public page", "GET /ur/privacy": "public page", "GET /ur/terms": "public page", "GET /ur/team": "permanent redirect to /admin/ (old address)",
    "GET /ur/features": "permanent redirect (old address)", "GET /ur/apps": "permanent redirect (old address)", "GET /ur/app-desktop": "permanent redirect (old address)", "GET /ur/app-mobile": "permanent redirect (old address)", "GET /ur/app-connector": "permanent redirect (old address)", "GET /ur/app-shopapp": "permanent redirect (old address)", "GET /ur/downloads": "permanent redirect (old address)", "GET /ur/updates": "permanent redirect (old address)", "GET /ur/docs": "permanent redirect (old address)", "GET /ur/docs-install": "permanent redirect (old address)", "GET /ur/docs-pair": "permanent redirect (old address)", "GET /ur/docs-pos": "permanent redirect (old address)", "GET /ur/docs-records": "permanent redirect (old address)", "GET /ur/docs-access": "permanent redirect (old address)", "GET /ur/docs-help": "permanent redirect (old address)", "GET /ur/integrations": "permanent redirect (old address)", "GET /ur/support": "permanent redirect (old address)",
    "GET /robots.txt": "public", "GET /downloads/{name}": "public release files from MUNSHI_DOWNLOADS_DIR; names are validated", "GET /site/releases.json": "public list of published releases",
    "OPTIONS /api/support": "CORS preflight; answers only for origins listed in MUNSHI_SITE_ORIGINS",
    "POST /api/support": "public contact form: fixed fields, length limits, honeypot, rate limited",
    "GET /app/": "static shell, contains no data",
    "GET /admin/": "static shell, contains no data",
    "GET /webhooks/whatsapp": "Meta verification handshake, checked against the verify token",
    "POST /webhooks/whatsapp": "authenticated by the X-Hub-Signature-256 signature",
}
# Routes that exist only on the shared cloud server (MUNSHI_ROLE=cloud), called by a shop computer rather than a person.
CLOUD_AGENT_ROUTES = {
    "POST /api/agent/enroll": "authenticated by a single-use enrollment code; rate limited per client IP",
    "POST /api/agent/chat": "authenticated by the shop's enrolled agent token (X-Munshi-Agent + Bearer); rate limited, entitlement and monthly allowance enforced",
    "POST /api/agent/logs": "authenticated by the shop's enrolled agent token; rate limited",
    "POST /api/agent/speak": "authenticated by the shop's enrolled agent token; rate limited; the answer sentence only, never stored",
    "POST /api/agent/khata/read": "authenticated by the shop's enrolled agent token; rate limited, AI approval and monthly allowance enforced; the picture is never stored",
    "POST /api/agent/transcribe": "authenticated by the shop's enrolled agent token; rate limited; 10 MB limit; the recording is never stored",
    "POST /api/agent/requests": "authenticated by the shop's enrolled agent token; rate limited; the shop computer reports a finished assistant request",
    "GET /api/agent/access": "authenticated by the shop's enrolled agent token; the shop's own AI approval status",
    "POST /api/agent/access/request": "authenticated by the shop's enrolled agent token; rate limited per agent; asks an admin to approve the AI assistant",
    "POST /api/agent/team/member": "authenticated by the shop's enrolled agent token; rate limited",
    "GET /v1/relay/hub": "WebSocket; authenticated by the enrolled agent token; another agent cannot take a connected hub id",
    "GET /v1/relay/hub/stream/{sid}": "WebSocket; agent token, and the agent must hold the hub the phone waits on",
    "GET /v1/relay/phone/{hub_id}": "WebSocket of TLS ciphertext only; the shop computer's client-certificate check is the authentication; rate limited per IP",
}
ALL_ROLES = ("staff", "admin", "owner", "accountant", "salesman", "viewer")


def _routes(app: web.Application):
    found = {}
    for resource in app.router.resources():
        if isinstance(resource, web.StaticResource):
            continue
        for route in resource:
            if route.method in ("HEAD", "*"):
                continue
            found[f"{route.method} {resource.canonical}"] = route.handler
    return found


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


async def test_every_route_declares_its_access_rule(make_env):
    env = await make_env(FakeLLM())
    routes = _routes(env.app)
    assert len(routes) > 60, "the inventory looks too small; did route registration change?"
    undeclared = [key for key, handler in routes.items() if key not in PUBLIC and getattr(handler, "required_roles", None) is None]
    assert not undeclared, f"routes with no access rule (add @requires/@endpoint, or list them in PUBLIC with a reason): {undeclared}"
    stale = [key for key in PUBLIC if key not in routes]
    assert not stale, f"PUBLIC lists routes that no longer exist: {stale}"
    assert not [k for k in PUBLIC if getattr(routes[k], "required_roles", None)], "a route cannot be both public and role-protected"


async def test_protected_routes_reject_anonymous_and_wrong_roles(make_env):
    env = await make_env(FakeLLM())
    store = env.app[STORE]
    store.create_user(None, "ops1", env.hashed, "staff")
    store.create_user(None, "admin1", env.hashed, "admin")
    tokens = {"staff": await env.login("ops1"), "admin": await env.login("admin1"), "owner": env.token}
    for role in ("accountant", "salesman", "viewer"):
        env.add_user(f"{role}-x", role)
        tokens[role] = await env.login(f"{role}-x")

    checked = 0
    for key, handler in _routes(env.app).items():
        roles = getattr(handler, "required_roles", None)
        if roles is None:
            continue
        method, path = key.split(" ", 1)
        url = _concrete(path)
        if getattr(handler, "device_route", False):      # authenticated by a device proof, not a bearer token alone
            for token in ("", "not-a-real-token", tokens["owner"], tokens["staff"]):
                status, body = await env.call(method, url, {} if method == "POST" else None, token=token)
                assert status == 401 and body.get("code") == "proof_missing", f"{key} answered {status} {body} without a device proof (token={token[:6]!r})"
            checked += 1
            continue
        status, body = await env.call(method, url, {} if method == "POST" else None, token="")
        assert status == 401, f"{key} answered {status} without a token"
        status, body = await env.call(method, url, {} if method == "POST" else None, token="not-a-real-token")
        assert status == 401, f"{key} answered {status} with a bogus token"
        for role in ALL_ROLES:
            if role in roles:
                continue
            status, body = await env.call(method, url, {} if method == "POST" else None, token=tokens[role])
            assert status == 403, f"{key} answered {status} to role {role}; allowed roles are {roles}"
            assert set(body) == {"error"}, f"{key} leaked more than an error message to a forbidden role: {sorted(body)}"
            checked += 1
    assert checked > 100, "too few role checks ran; the inventory may be broken"


async def test_tenant_users_cannot_use_staff_routes_and_staff_cannot_use_shop_routes(make_env):
    """A shop owner must never reach the operator API, and an operator account (no tenant) must not read shop data."""
    env = await make_env(FakeLLM())
    env.app[STORE].create_user(None, "ops2", env.hashed, "staff")
    ops = await env.login("ops2")
    for path in ("/api/admin/tenants", "/api/admin/audit", "/api/admin/usage", "/api/admin/overview"):
        assert (await env.call("GET", path))[0] == 403, path
    for path in ("/api/customers", "/api/stock", "/api/today", "/api/entries"):
        assert (await env.call("GET", path, token=ops))[0] == 403, path


async def test_cloud_role_routes_each_declare_their_access_rule(tmp_path):
    """The shared cloud server has routes the shop computer's server does not (the AI proxy), and lacks the shop's own.
    Same rule: every route declares who may call it, or is listed with the reason it needs no login."""
    from munshi_cloud.app import Settings, create_app

    routes = _routes(create_app(Settings(db_path=str(tmp_path / "cloud.sqlite"), role="cloud")))
    declared = {**PUBLIC, **CLOUD_AGENT_ROUTES}
    undeclared = [k for k, h in routes.items() if k not in declared and getattr(h, "required_roles", None) is None]
    assert not undeclared, f"cloud routes with no access rule: {undeclared}"
    for key in CLOUD_AGENT_ROUTES:
        assert key in routes, f"{key} should be served by the cloud role"
    assert not [k for k in routes if k.endswith("/agent/ws")], "the old agent WebSocket is gone"
    # Shop data never reaches the cloud: none of the shop's own routes is served there.
    for forbidden in ("GET /api/customers", "GET /api/stock", "GET /api/daybook", "GET /api/today", "POST /api/import/commit"):
        assert forbidden not in routes, f"{forbidden} must not exist on the cloud role"
    assert not [k for k in routes if "/api/pos/" in k], "the POS agent's set-up routes belong to the shop computer only"


async def test_enrollment_and_the_ai_proxy_are_not_served_by_a_shop_computer(make_env):
    env = await make_env(FakeLLM())
    keys = set(_routes(env.app))
    for key in CLOUD_AGENT_ROUTES:
        assert key not in keys, f"{key} is the cloud's job; a shop computer must not serve it"

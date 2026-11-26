import json
import time

import pytest
from conftest import FakeLLM
from harness import FakeHttp, make_env  # noqa: F401  (fixture)
from munshi_cloud.api import ASSISTANT, SHOP, STORE
from munshi_cloud.messaging import MetaWhatsApp
from munshi_cloud.security import hash_password
from test_messaging import META_ENV
from test_shopapi import agent

JOIN_PASSWORD = "salesman-password-123"


@pytest.fixture
async def desk(make_env):
    env = await make_env(FakeLLM(), results=agent)
    env.add_user("accountant1", "accountant"), env.add_user("salesman1", "salesman"), env.add_user("viewer1", "viewer")
    env.tokens = {r: await env.login(f"{r}1") for r in ("accountant", "salesman", "viewer")}
    return env


async def configured(make_env, *responses):
    http = FakeHttp(*responses)
    env = await make_env(FakeLLM(), results=agent, messaging=MetaWhatsApp(META_ENV, http))
    env.http_fake = http
    return env


async def staff_token(env):
    env.app[STORE].create_user(None, "ops", hash_password("staff-password-123"), "staff")
    return await env.login("ops", "staff-password-123")


# ------------------------------------------------------------------ team and invitations


async def test_team_lists_people_with_the_screens_labels(desk):
    status, out = await desk.call("GET", "/api/team")
    names = {m["name"]: m for m in out["items"]}
    assert status == 200 and {m["role"] for m in out["items"]} == {"Owner", "Accountant", "Salesman", "Read-only"}
    assert set(names["owner1"]) == {"id", "name", "role", "phone", "status", "last_active"} and names["owner1"]["status"] == "Active" and names["owner1"]["last_active"]
    assert (await desk.call("GET", "/api/team", token=desk.tokens["viewer"]))[0] == 403          # the team is the owner's (docs/PERMISSIONS.md)
    _, other = await desk.other_tenant()
    assert [m["name"] for m in (await desk.call("GET", "/api/team", token=other))[1]["items"]] == ["owner-other"]


async def test_without_whatsapp_the_owner_gets_the_code_to_hand_over(desk):
    status, out = await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Salesman"})
    assert status == 200 and out["status"] == "waiting_setup" and len(out["code"]) == 14 and out["code"].count("-") == 2
    invited = [m for m in (await desk.call("GET", "/api/team"))[1]["items"] if m["status"] == "Invited"]
    assert invited == [{"id": invited[0]["id"], "name": "+92 300 1234567", "role": "Salesman", "phone": "+92 300 1234567", "status": "Invited", "last_active": None}]
    stored = desk.app[STORE]._one("SELECT code_hash FROM invites")["code_hash"]
    assert out["code"] not in stored and len(stored) == 64                                           # only a hash is kept


async def test_with_whatsapp_the_code_is_sent_not_shown(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.I"}]}))
    status, out = await env.call("POST", "/api/team/invite", {"phone": "03001234567", "role": "Accountant"})
    assert out == {"ok": True, "status": "sent"}
    body = env.http_fake.requests[0]["json"]
    assert body["template"]["name"] == "team_invite" and body["to"] == "923001234567"
    assert len(body["template"]["components"][0]["parameters"][1]["text"]) == 14                     # the code travelled over WhatsApp only


async def test_a_failed_send_falls_back_to_showing_the_code(make_env):
    env = await configured(make_env, (400, {"error": {"message": "Template not approved"}}))
    _, out = await env.call("POST", "/api/team/invite", {"phone": "03001234567", "role": "Salesman"})
    assert out["status"] == "not_sent" and out["error"] == "Template not approved" and out["code"]


@pytest.mark.parametrize("body", [{"phone": "0300 1234567", "role": "Admin"}, {"phone": "12345", "role": "Salesman"}, {"role": "Salesman"}, {"phone": 5, "role": "Salesman"}, {"phone": "042 1234567", "role": "Salesman"}])
async def test_invite_validation(desk, body):
    assert (await desk.call("POST", "/api/team/invite", body))[0] == 400


async def test_only_the_owner_invites(desk):
    for role in ("accountant", "salesman", "viewer"):
        assert (await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Salesman"}, token=desk.tokens[role]))[0] == 403


async def test_joining_creates_a_user_with_the_invited_role_once(desk):
    code = (await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Salesman"}))[1]["code"]
    join = {"code": code.lower(), "username": "imran", "password": JOIN_PASSWORD, "name": "Imran Sheikh"}                  # codes are not case sensitive
    status, out = await desk.call("POST", "/api/team/join", join, token="")
    assert status == 201 and out == {"ok": True}
    token = await desk.login("imran", JOIN_PASSWORD)
    assert (await desk.call("GET", "/api/me", token=token))[1]["role"] == "salesman"
    people = {m["name"]: m for m in (await desk.call("GET", "/api/team"))[1]["items"]}
    assert people["Imran Sheikh"]["phone"] == "+92 300 1234567" and people["Imran Sheikh"]["status"] == "Active" and not [m for m in people.values() if m["status"] == "Invited"]
    assert (await desk.call("POST", "/api/team/join", {**join, "username": "imran2"}, token=""))[0] == 401           # one use only
    assert desk.app[STORE]._one("SELECT action FROM audit_log WHERE action = 'team.join'")


async def test_join_rejects_bad_codes_taken_names_and_weak_passwords(desk):
    code = (await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Read-only"}))[1]["code"]
    base = {"code": code, "username": "hamza", "password": JOIN_PASSWORD}
    assert (await desk.call("POST", "/api/team/join", {**base, "code": "AAAA-BBBB-CCCC"}, token=""))[0] == 401
    assert (await desk.call("POST", "/api/team/join", {**base, "username": "owner1"}, token=""))[0] == 409
    assert (await desk.call("POST", "/api/team/join", {**base, "password": "short"}, token=""))[0] == 400
    assert (await desk.call("POST", "/api/team/join", {**base, "username": "x"}, token=""))[0] == 400
    assert (await desk.call("POST", "/api/team/join", base, token=""))[0] == 201                                       # and the valid one still works afterwards


async def test_an_expired_or_replaced_invitation_does_not_work(desk):
    old = (await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Salesman"}))[1]["code"]
    new = (await desk.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Accountant"}))[1]["code"]
    assert (await desk.call("POST", "/api/team/join", {"code": old, "username": "a1b2c3", "password": JOIN_PASSWORD}, token=""))[0] == 401   # replaced by the newer one
    with desk.app[STORE]._tx() as c:
        c.execute("UPDATE invites SET expires_at = ? WHERE status = 'pending'", (time.time() - 1,))
    assert (await desk.call("POST", "/api/team/join", {"code": new, "username": "a1b2c3", "password": JOIN_PASSWORD}, token=""))[0] == 401
    assert [m for m in (await desk.call("GET", "/api/team"))[1]["items"] if m["status"] == "Invited"] == []


async def test_join_is_rate_limited(desk):
    for _ in range(10):
        await desk.call("POST", "/api/team/join", {"code": "AAAA-BBBB-CCCC", "username": "nobody", "password": JOIN_PASSWORD}, token="")
    assert (await desk.call("POST", "/api/team/join", {"code": "AAAA-BBBB-CCCC", "username": "nobody", "password": JOIN_PASSWORD}, token=""))[0] == 429


# ------------------------------------------------------------------ activity, plan, connections


async def test_activity_shows_what_happened_and_scopes_it_by_role(desk):
    await desk.call("POST", "/api/pin", {"pin": "1234"})
    await desk.call("POST", "/api/customers/Bilal%20Medical%7C3001112223/credit-limit", {"limit": 120000, "pin": "1234"})
    _, draft = await desk.call("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Rehman", "amount": 5000}}, token=desk.tokens["salesman"])
    await desk.call("POST", f"/api/entries/{draft['id']}/confirm", {}, token=desk.tokens["salesman"])
    await desk.ask("sales today")
    status, out = await desk.call("GET", "/api/activity")
    texts = {i["text"] for i in out["items"]}
    assert status == 200 and {"id", "at", "who", "kind", "text", "confirmed", "model"} == set(out["items"][0])
    assert "Credit limit for Bilal Medical changed to Rs 120,000" in texts and "Payment received of Rs 5,000 saved" in texts and "Asked: sales today" in texts
    by_text = {i["text"]: i for i in out["items"]}
    assert by_text["Credit limit for Bilal Medical changed to Rs 120,000"]["confirmed"] == "PIN" and by_text["Credit limit for Bilal Medical changed to Rs 120,000"]["kind"] == "security"
    assert by_text["Payment received of Rs 5,000 saved"]["who"] == "salesman1"
    assert [i["at"] for i in out["items"]] == sorted((i["at"] for i in out["items"]), reverse=True)
    mine = (await desk.call("GET", "/api/activity", token=desk.tokens["salesman"]))[1]["items"]
    assert {i["who"] for i in mine} == {"salesman1"} and any("Payment received" in i["text"] for i in mine)
    _, other = await desk.other_tenant()
    assert (await desk.call("GET", "/api/activity", token=other))[1]["items"] == []


async def test_activity_does_not_leak_question_text_when_content_logging_is_off(make_env):
    from munshi_cloud.aiconfig import PrivacyConfig

    env = await make_env(FakeLLM(), results=agent)
    env.app[ASSISTANT].telemetry.privacy = PrivacyConfig(log_content="none")
    await env.ask("sales today")
    assert (await env.call("GET", "/api/activity"))[1]["items"][0]["text"] == "Asked a question"


async def test_plan_reports_usage_and_the_configured_price(desk, monkeypatch):
    await desk.ask("sales today")
    store = desk.app[STORE]
    owner_id = store.user_by_username("owner1")["id"]
    store._conn.execute(
        """INSERT INTO ai_requests
           (id, created_at, tenant_id, user_id, channel, query, route, status, provider, model, input_tokens, output_tokens, cost_usd, total_ms)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("model-usage", time.time(), desk.tenant["id"], owner_id, "text", "Which customer owes the most?", "llm", "ok", "openai", "gpt-4o-mini", 2000, 120, 0.00037, 1500),
    )
    status, plan = await desk.call("GET", "/api/plan")
    assert status == 200 and set(plan) == {"name", "price", "quota", "used", "renews", "invoices", "ai_usage"} and plan["name"] == "Pilot" and plan["quota"] == 1000 and plan["used"] == 1
    assert plan["price"] == "Free during the pilot" and plan["invoices"] == [] and plan["renews"].startswith("1 ")
    assert plan["ai_usage"]["mine"]["requests"] == 2
    assert plan["ai_usage"]["mine"]["model_requests"] == 1
    assert plan["ai_usage"]["mine"]["input_tokens"] == 2000
    assert plan["ai_usage"]["mine"]["output_tokens"] == 120
    assert plan["ai_usage"]["mine"]["cost_usd"] == pytest.approx(0.00037)
    assert plan["ai_usage"]["recent"][0]["question"] == "Which customer owes the most?"
    monkeypatch.setenv("MUNSHI_PLANS", json.dumps([{"name": "Pilot", "price": 3500}]))
    assert (await desk.call("GET", "/api/plan"))[1]["price"] == "Rs 3,500 a month"


async def test_connections_without_whatsapp(desk):
    status, out = await desk.call("GET", "/api/connections")
    assert status == 200 and out == {"whatsapp": {"linked": False, "number": None, "templates": []}, "voice": {"replyWithVoice": True, "language": "ur-PK"}}
    await desk.call("POST", "/api/settings", {"replyWithVoice": False, "voiceLanguage": "ps-AF"})
    assert (await desk.call("GET", "/api/connections"))[1]["voice"] == {"replyWithVoice": False, "language": "ps-AF"}


async def test_connections_with_whatsapp_shows_the_number_and_template_approvals(make_env):
    env = await configured(make_env, (200, {"display_phone_number": "+92 300 1234567", "verified_name": "Munshi", "quality_rating": "GREEN"}),
                           (200, {"data": [{"name": "payment_reminder", "status": "APPROVED", "language": "ur"}]}))
    out = (await env.call("GET", "/api/connections"))[1]
    assert out["whatsapp"] == {"linked": True, "number": "+92 300 1234567", "templates": [{"name": "payment_reminder", "status": "Approved"}]}


# ------------------------------------------------------------------ export and delete


async def seed(env):
    await env.call("POST", "/api/settings", {"shopName": "Bilal Medical Store"})
    await env.call("POST", "/api/pin", {"pin": "1234"})
    _, d = await env.call("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Rehman", "amount": 5000}})
    await env.call("POST", f"/api/entries/{d['id']}/confirm", {})
    env.app[ASSISTANT].manager.remember_explicit(tenant_id=env.tenant["id"], user_id=env.app[STORE].user_by_username("owner1")["id"], content="Prefers amounts in lakh")
    await env.ask("sales today")


async def test_export_contains_everything_and_no_credentials(desk):
    await seed(desk)
    async with desk.http.post(desk.url + "/api/data/export", json={}, headers={"Authorization": f"Bearer {desk.token}"}) as r:
        assert r.status == 200 and "munshi-export.json" in r.headers["Content-Disposition"] and r.headers["Cache-Control"] == "no-store"
        text = await r.text()
    package = json.loads(text)
    assert package["settings"][0]["tenant_id"] == desk.tenant["id"] and package["entries"][0]["total"] == 5000.0 and package["memories"][0]["content"] == "Prefers amounts in lakh"
    assert {u["username"] for u in package["shop"]["users"]} >= {"owner1", "salesman1"} and package["conversations"] and package["activity"]
    for forbidden in ("password_hash", "scrypt$", "pin_hash", "token_hash", desk.token):
        assert forbidden not in text
    for role in ("accountant", "salesman", "viewer"):
        assert (await desk.call("POST", "/api/data/export", {}, token=desk.tokens[role]))[0] == 403


async def test_export_is_scoped_to_the_tenant(desk):
    await seed(desk)
    other_tenant, other = await desk.other_tenant()
    async with desk.http.post(desk.url + "/api/data/export", json={}, headers={"Authorization": f"Bearer {other}"}) as r:
        package = json.loads(await r.text())
    assert package["entries"] == [] and package["memories"] == [] and "Rehman" not in json.dumps(package)


async def test_delete_needs_the_pin_then_erases_the_cloud_copy_only(desk):
    await seed(desk)
    assert (await desk.call("POST", "/api/data/delete", {"pin": "0000"}))[0] == 403
    assert (await desk.call("POST", "/api/data/delete", {}))[0] == 403
    for role in ("accountant", "salesman", "viewer"):
        assert (await desk.call("POST", "/api/data/delete", {"pin": "1234"}, token=desk.tokens[role]))[0] == 403
    assert (await desk.call("POST", "/api/data/delete", {"pin": "1234"}))[0] == 200
    store = desk.app[STORE]
    assert store._one("SELECT COUNT(*) AS n FROM entries")["n"] == 0 and store._one("SELECT COUNT(*) AS n FROM memory_items")["n"] == 0 and store._one("SELECT COUNT(*) AS n FROM threads")["n"] == 0
    assert store._one("SELECT query, output FROM ai_requests") == {"query": None, "output": None} and store._one("SELECT question FROM query_log")["question"] == "[deleted]"
    assert (await desk.call("GET", "/api/settings"))[1]["shopName"] == ""
    assert store._one("SELECT COUNT(*) AS n FROM users")["n"] >= 4 and store.get_tenant(desk.tenant["id"]) and store._one("SELECT action FROM audit_log WHERE action = 'data.delete'")
    assert (await desk.call("GET", "/api/me"))[0] == 200                                           # the owner can still sign in and start again
    async with desk.http.post(desk.url + "/api/data/export", json={}, headers={"Authorization": f"Bearer {desk.token}"}) as r:
        assert json.loads(await r.text())["entries"] == []


async def test_deleting_one_tenants_data_leaves_another_alone(desk):
    await seed(desk)
    other_tenant, other = await desk.other_tenant()
    desk.app[SHOP].add_reminder(tenant_id=other_tenant["id"], user_id="u", key="k", name="N", phone="923001234567", amount=1, message="m", language="ur", send_at=time.time(), status="scheduled")
    await desk.call("POST", "/api/data/delete", {"pin": "1234"})
    assert len(desk.app[SHOP].reminders(other_tenant["id"])) == 1


# ------------------------------------------------------------------ the staff console's panels


async def test_staff_panels_have_the_exact_shapes_the_console_reads(desk):
    await desk.ask("sales today")
    staff = await staff_token(desk)
    status, o = await desk.call("GET", "/api/admin/overview", token=staff)
    assert status == 200 and set(o) == {"questionsToday", "failedToday", "p95Seconds", "confirmRejectRate", "series"} and o["questionsToday"] == 1 and len(o["series"]) == 7 and o["series"][-1] == 1
    status, m = await desk.call("GET", "/api/admin/messaging", token=staff)
    assert status == 200 and set(m) >= {"window", "templates", "failures"} and set(m["window"]) == {"delivered", "read", "failed"} and m["templates"] == [] and m["configured"] is False
    status, q = await desk.call("GET", "/api/admin/quality", token=staff)
    assert status == 200 and set(q["versions"]) == {"planner", "catalogue", "prompt", "asr"} and q["versions"]["planner"] == "gpt-4o-mini"
    assert all(set(x) == {"label", "value", "target", "ok"} for x in q["metrics"]) and q["metrics"][0]["value"] == "100.0%"
    status, b = await desk.call("GET", "/api/admin/billing", token=staff)
    assert status == 200 and set(b) >= {"plans", "costPerTenant"} and b["plans"][0] == {"name": "Pilot", "price": 0.0} and b["currency"] == "USD" and "MUNSHI_USD_PKR" in b["note"]
    assert {c["name"] for c in b["costPerTenant"]} == {"Bilal Medical"} and all(set(c) == {"name", "cost", "price"} for c in b["costPerTenant"])


async def test_billing_converts_costs_when_a_rate_is_set(desk, monkeypatch):
    monkeypatch.setenv("MUNSHI_USD_PKR", "280")
    desk.app[STORE]._conn.execute("INSERT INTO ai_requests (id, created_at, tenant_id, channel, status) VALUES ('r1', ?, ?, 'text', 'ok')", (time.time(), desk.tenant["id"]))
    desk.app[STORE]._conn.execute("INSERT INTO ai_calls (request_id, created_at, component, status, cost_usd) VALUES ('r1', ?, 'interpreter', 'ok', 0.5)", (time.time(),))
    b = (await desk.call("GET", "/api/admin/billing", token=await staff_token(desk)))[1]
    assert b["currency"] == "PKR" and b["note"] == "" and b["costPerTenant"][0]["cost"] == 140.0


async def test_quality_reflects_corrections_and_evals(desk):
    store, now = desk.app[STORE], time.time()
    for i, corrected in enumerate([0, 0, 0, 1]):
        store._conn.execute("INSERT INTO ai_requests (id, created_at, tenant_id, channel, status, user_corrected, needed_confirmation, total_ms) VALUES (?,?,?,?,?,?,?,?)",
                            (f"q{i}", now, desk.tenant["id"], "text", "ok", corrected, corrected, 1500))
    store._conn.execute("INSERT INTO eval_runs (id, created_at, finished_at, mode, model, cases, passed) VALUES ('e1', ?, ?, 'full', 'gpt-4o-mini', 40, 36)", (now, now))
    q = (await desk.call("GET", "/api/admin/quality", token=await staff_token(desk)))[1]
    metrics = {m["label"]: m for m in q["metrics"]}
    assert metrics["Questions understood without a correction"] == {"label": "Questions understood without a correction", "value": "75.0%", "target": "95% or better", "ok": False}
    assert metrics["Reply time (p95)"]["value"] == "1.5 s" and metrics["Latest evaluation (gpt-4o-mini)"]["value"] == "90.0%"


async def test_staff_panels_are_staff_only(desk):
    for path in ("/api/admin/overview", "/api/admin/messaging", "/api/admin/quality", "/api/admin/billing"):
        assert (await desk.call("GET", path))[0] == 403                                            # an owner is not staff
        assert (await desk.call("GET", path, token="bogus"))[0] == 401


async def test_staff_panels_work_when_ai_usage_lives_in_the_logs_database(desk, tmp_path):
    """Live layout: ai_requests and query_log sit in the Logs database, the shared server holds no reminders (ORA-00942 before)."""
    from munshi_cloud.api import TELEMETRY
    from munshi_cloud.store import Store

    core, telemetry, token = desk.app[STORE], desk.app[TELEMETRY], await staff_token(desk)
    logs = Store(str(tmp_path / "logs.sqlite"))
    type(telemetry)(logs, telemetry.privacy)                 # creates the AI usage tables in the logs database
    logs._conn.execute("INSERT INTO ai_requests (id, created_at, tenant_id, channel, status, total_ms) VALUES ('r1', ?, ?, 'text', 'ok', 900)", (time.time(), desk.tenant["id"]))
    for table in ("ai_requests", "query_log"):
        core._conn.execute(f"DROP TABLE {table}")
    telemetry.store, core.logs, desk.app[SHOP].role = logs, logs, "cloud"
    for path in ("/api/admin/overview", "/api/admin/messaging", "/api/admin/quality", "/api/admin/usage", "/api/admin/requests"):
        status, body = await desk.call("GET", path, token=token)
        assert status == 200, (path, body)
    assert (await desk.call("GET", "/api/admin/overview", token=token))[1]["questionsToday"] == 1

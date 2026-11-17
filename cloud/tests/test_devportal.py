import asyncio
import json
import time

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import ASSISTANT, STORE, TELEMETRY
from munshi_cloud.app import Settings, create_app
from munshi_cloud.devportal.auth import DEV_AUTH
from munshi_cloud.db import DatabaseError
from munshi_cloud.llm import CallRecord, Trace
from test_shopapi import agent

PASSWORD = "developer-password-123"


@pytest.fixture(autouse=True)
def portal_on(monkeypatch):
    monkeypatch.setenv("MUNSHI_PLUGINS", "munshi_cloud.devportal")
    monkeypatch.setenv("MUNSHI_DEV_PORTAL", "1")
    monkeypatch.delenv("MUNSHI_DEV_ALLOWED_IPS", raising=False)


@pytest.fixture
async def portal(make_env):
    env = await make_env(FakeLLM(), results=agent)
    auth = env.app[DEV_AUTH]
    for role in ("dev_viewer", "dev_analyst", "dev_admin"):
        auth.create_user(role.replace("dev_", "d-"), PASSWORD, role)
    env.dev = {}
    for role in ("viewer", "analyst", "admin"):
        status, body = await env.call("POST", "/api/dev/auth/login", {"username": f"d-{role}", "password": PASSWORD}, token="")
        assert status == 200, body
        env.dev[role] = body["token"]
    return env


def seed(env, n=6, **over):
    """Requests with their model calls, written the way the real pipeline writes them."""
    tel, ids = env.app[TELEMETRY], []
    for i in range(n):
        trace = Trace()
        trace.add(CallRecord("interpreter", "openai", "gpt-4o-mini", "ok", 300 + i, 80, ttft_ms=300 + 50 * i, total_ms=800 + 100 * i, retries=1 if i == 0 else 0, cost_usd=0.0002))
        trace.add(CallRecord("composer", "openai", "gpt-4o-mini", "ok", 100, 40, ttft_ms=200, total_ms=500, cost_usd=0.0001))
        if i == 1:
            trace.add(CallRecord("memory_manager", "openai", "gpt-4o-mini", "ok", 400, 90, total_ms=1200, cost_usd=0.0003))
        if i == 2:
            trace.add(CallRecord("interpreter", "openai", "gpt-4o-mini", "error", total_ms=300, retries=2, error="HTTP 429: rate limited"))
        fields = dict(tenant_id=env.tenant["id"], user_id="u-ali" if i % 2 else "u-bilal", thread_id=f"thr_{i}", channel="voice" if i % 3 == 0 else "text",
                      query=f"Call Bilal on 0300-123456{i}", transcript=f"Call Bilal on 0300-123456{i}" if i % 3 == 0 else None, language="ur" if i % 2 == 0 else "en",
                      language_confidence=0.9 - 0.1 * (i % 3), stt_confidence=0.8 if i % 3 == 0 else None, interpretation_confidence=0.8, translation_confidence=0.7,
                      status="error" if i == 2 else "ok", output="Done. Rs 24,000", needed_confirmation=1 if i == 3 else 0, confirmation_reason="transcription" if i == 3 else None,
                      user_corrected=1 if i == 4 else 0, total_ms=1000 + 200 * i, memory_ms=4, memory_used=[f"mem_{i}"], temperature=0.2, prompt_version="abc123")
        fields.update(over)
        rid = f"req_seed{i}"
        tel.record(rid, trace, **fields)
        ids.append(rid)
    return ids


async def status_of(env, method, path, **kwargs):
    """Status only: a missing route answers plain text, not JSON."""
    async with env.http.request(method, env.url + path, **kwargs) as r:
        return r.status


async def get(env, path, role="analyst"):
    return await env.call("GET", path, token=env.dev[role])


# ------------------------------------------------------------------ the portal is opt-in


async def test_without_the_flag_the_portal_does_not_exist(make_env, monkeypatch):
    monkeypatch.setenv("MUNSHI_DEV_PORTAL", "0")
    env = await make_env(FakeLLM(), results=agent)
    assert await status_of(env, "GET", "/api/dev/summary") == 404
    assert await status_of(env, "GET", "/dev/") == 404


async def test_without_the_plugin_listed_nothing_is_installed(make_env, monkeypatch):
    monkeypatch.delenv("MUNSHI_PLUGINS")
    env = await make_env(FakeLLM(), results=agent)
    assert await status_of(env, "GET", "/api/dev/summary") == 404


async def test_a_plugin_that_cannot_load_stops_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("MUNSHI_PLUGINS", "munshi_cloud.no_such_plugin")
    with pytest.raises(ImportError):
        create_app(Settings(db_path=str(tmp_path / "x.sqlite")), llm=FakeLLM())


async def test_the_page_is_served_when_enabled(portal):
    async with portal.http.get(portal.url + "/dev/") as r:
        assert r.status == 200 and "default-src 'self'" in r.headers["Content-Security-Policy"]


# ------------------------------------------------------------------ authentication, isolation, lockout


async def test_login_and_me(portal):
    status, me = await get(portal, "/api/dev/me", "analyst")
    assert status == 200 and me["username"] == "d-analyst" and me["role"] == "dev_analyst" and me["id"]
    assert (await portal.call("POST", "/api/dev/auth/login", {"username": "d-analyst", "password": "wrong-password-123"}, token=""))[0] == 401
    assert (await portal.call("POST", "/api/dev/auth/login", {"username": "nobody", "password": "x"}, token=""))[0] == 401
    assert (await portal.call("POST", "/api/dev/auth/logout", {}, token=portal.dev["analyst"]))[0] == 200
    assert (await get(portal, "/api/dev/me", "analyst"))[0] == 401


async def test_lockout_after_repeated_failures(portal):
    for _ in range(5):
        await portal.call("POST", "/api/dev/auth/login", {"username": "d-viewer", "password": "wrong-password-123"}, token="")
    assert (await portal.call("POST", "/api/dev/auth/login", {"username": "d-viewer", "password": PASSWORD}, token=""))[0] == 423


async def test_shop_and_staff_tokens_are_worthless_on_the_portal_and_the_reverse(portal):
    shop_token = portal.token
    for path in ("/api/dev/summary", "/api/dev/requests", "/api/dev/me", "/api/dev/audit"):
        assert (await portal.call("GET", path, token=shop_token))[0] == 401
    for path in ("/api/settings", "/api/today", "/api/me"):
        assert (await portal.call("GET", path, token=portal.dev["admin"]))[0] == 401


# RBAC: every route against every role. Minimum role per route.
ROUTES = [
    ("GET", "/api/dev/summary", 0), ("GET", "/api/dev/timeseries", 0), ("GET", "/api/dev/usage/users", 0), ("GET", "/api/dev/usage/models", 0), ("GET", "/api/dev/usage/components", 0),
    ("GET", "/api/dev/performance", 0), ("GET", "/api/dev/errors", 0), ("GET", "/api/dev/quality", 0), ("GET", "/api/dev/evals", 0), ("GET", "/api/dev/memory/compactions", 0),
    ("GET", "/api/dev/config", 0), ("GET", "/api/dev/me", 0),
    ("GET", "/api/dev/requests", 1), ("GET", "/api/dev/requests/req_seed0", 1),
    ("GET", "/api/dev/settings", 2), ("POST", "/api/dev/settings", 2), ("GET", "/api/dev/audit", 2), ("GET", "/api/dev/users", 2), ("POST", "/api/dev/users", 2),
    ("POST", "/api/dev/evals/run", 2),
]


async def test_the_role_matrix(portal):
    seed(portal)
    roles = ["viewer", "analyst", "admin"]
    for method, path, minimum in ROUTES:
        for rank, role in enumerate(roles):
            if method == "POST":
                body = {"mode": "live"} if path.endswith("run") else {}
                status, _ = await portal.call("POST", path, body, token=portal.dev[role])
            else:
                status, _ = await get(portal, path, role)
            if rank < minimum:
                assert status == 403, f"{role} reached {method} {path} ({status})"
            else:
                assert status not in (401, 403), f"{role} was refused {method} {path} ({status})"
        assert (await portal.call(method, path, {} if method == "POST" else None, token="bogus"))[0] == 401


async def test_the_audit_log_cannot_be_edited_or_deleted(portal):
    portal.app[DEV_AUTH].audit(None, "test.event")
    store = portal.app[STORE]
    with pytest.raises(DatabaseError, match="append-only"):
        store._conn.execute("UPDATE dev_audit SET action = 'x'")
    with pytest.raises(DatabaseError, match="append-only"):
        store._conn.execute("DELETE FROM dev_audit")


async def test_network_allow_list_hides_the_portal_entirely(make_env, monkeypatch):
    monkeypatch.setenv("MUNSHI_DEV_ALLOWED_IPS", "10.0.0.0/8, 192.168.1.0/24")
    env = await make_env(FakeLLM(), results=agent)
    env.app[DEV_AUTH].create_user("d-admin", PASSWORD, "dev_admin")
    login = {"username": "d-admin", "password": PASSWORD}
    assert await status_of(env, "POST", "/api/dev/auth/login", json=login) == 404                    # we connect from 127.0.0.1
    assert await status_of(env, "GET", "/dev/") == 404
    assert await status_of(env, "GET", "/dev/index.html") == 404
    monkeypatch.setenv("MUNSHI_DEV_ALLOWED_IPS", "127.0.0.0/8")
    assert (await env.call("POST", "/api/dev/auth/login", {"username": "d-admin", "password": PASSWORD}, token=""))[0] == 200


# ------------------------------------------------------------------ privacy


async def test_text_is_redacted_for_analysts_even_when_raw_text_is_stored(portal):
    from dataclasses import replace

    tel = portal.app[TELEMETRY]
    tel.privacy = replace(tel.privacy, log_content="full")
    seed(portal, n=2)
    status, out = await get(portal, "/api/dev/requests/req_seed0", "analyst")
    assert status == 200 and out["revealed"] is False and out["content_mode"] == "full"
    assert "0300-1234560" not in json.dumps(out) and "[phone]" in out["query"] and "[phone]" in out["transcript"]
    listing = (await get(portal, "/api/dev/requests", "analyst"))[1]["items"]
    assert all("0300" not in (r["query"] or "") for r in listing) and "[phone]" in listing[0]["query"]
    # "full" keeps the raw text, but only ENCRYPTED: the clear column holds the redacted form, so a leaked database does not leak customers
    stored = portal.app[STORE]._one("SELECT query, query_ct FROM ai_requests WHERE id = 'req_seed0'")
    assert "0300-1234560" not in stored["query"] and "[phone]" in stored["query"] and stored["query_ct"] and b"0300" not in bytes(stored["query_ct"])


async def test_raw_content_needs_an_admin_and_a_reason_and_leaves_a_trace(portal):
    from dataclasses import replace

    tel = portal.app[TELEMETRY]
    tel.privacy = replace(tel.privacy, log_content="full")
    seed(portal, n=1)
    path = "/api/dev/requests/req_seed0?reveal=1"
    assert (await get(portal, path + "&reason=looking around", "analyst"))[0] == 403
    assert (await get(portal, path + "&reason=looking around", "viewer"))[0] == 403
    assert (await get(portal, path, "admin"))[0] == 400
    assert (await get(portal, path + "&reason=short", "admin"))[0] == 400
    assert portal.app[STORE]._one("SELECT COUNT(*) AS n FROM dev_audit WHERE action = 'request.reveal'")["n"] == 0     # refused attempts reveal nothing and are not "reveals"
    status, out = await get(portal, path + "&reason=Investigating complaint about a wrong answer", "admin")
    assert status == 200 and out["revealed"] is True and "0300-1234560" in out["query"] and out["memory_items"] == []
    entry = portal.app[STORE]._one("SELECT * FROM dev_audit WHERE action = 'request.reveal'")
    assert entry["target"] == "req_seed0" and entry["reason"] == "Investigating complaint about a wrong answer" and entry["actor_id"] and entry["ip"]


async def test_reveal_returns_the_memories_the_answer_used(portal):
    from munshi_cloud.api import ASSISTANT

    mgr = portal.app[ASSISTANT].manager
    item = mgr.remember_explicit(tenant_id=portal.tenant["id"], user_id="u-bilal", content="Prefers amounts in lakh")
    seed(portal, n=1, memory_used=[item["id"]])
    detail = (await get(portal, "/api/dev/requests/req_seed0", "analyst"))[1]
    assert detail["memory_used"] == [item["id"]] and "memory_items" not in detail                  # analysts see ids only
    revealed = (await get(portal, "/api/dev/requests/req_seed0?reveal=1&reason=checking memory relevance", "admin"))[1]
    assert revealed["memory_items"][0]["content"] == "Prefers amounts in lakh"


async def test_in_redacted_and_none_modes_no_raw_text_exists_to_reveal(portal):
    seed(portal, n=1)                                                       # default mode is redacted
    out = (await get(portal, "/api/dev/requests/req_seed0?reveal=1&reason=checking what is stored", "admin"))[1]
    assert out["content_mode"] == "redacted" and "0300" not in out["query"]


async def test_text_search_is_limited_while_raw_text_is_stored(portal):
    from dataclasses import replace

    seed(portal, n=3)
    assert (await get(portal, "/api/dev/requests?q=Bilal", "analyst"))[1]["total"] == 3          # redacted mode: searching is safe
    tel = portal.app[TELEMETRY]
    tel.privacy = replace(tel.privacy, log_content="full")
    assert (await get(portal, "/api/dev/requests?q=1234", "analyst"))[0] == 403                  # would reveal digits by inference
    assert (await get(portal, "/api/dev/requests?q=Bilal", "admin"))[0] == 200
    assert (await get(portal, "/api/dev/requests?q=%25", "admin"))[1]["total"] == 0              # LIKE wildcards are escaped, not interpreted


async def test_no_response_contains_a_credential(portal, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-PORTALSECRET1234567890")
    monkeypatch.setenv("XAI_API_KEY", "xai-PORTALSECRET1234567890")
    seed(portal)
    blob = ""
    for method, path, _ in ROUTES:
        if method == "GET":
            blob += json.dumps((await get(portal, path, "admin"))[1], default=str)
    assert "PORTALSECRET" not in blob and "password_hash" not in blob and "scrypt$" not in blob and portal.dev["admin"] not in blob
    config = (await get(portal, "/api/dev/config", "viewer"))[1]
    assert config["primary"]["credentials"] == "configured" and config["stt"]["credentials"] == "configured"


# ------------------------------------------------------------------ the numbers


async def test_summary_kpis(portal):
    seed(portal, n=6)
    status, s = await get(portal, "/api/dev/summary", "viewer")
    assert status == 200 and s["requests"] == 6 and s["errors"] == 1 and s["error_rate"] == pytest.approx(1 / 6, abs=1e-3)
    assert s["latency_ms"]["p50"] in (1600, 1800) and s["latency_ms"]["p95"] == 2000 and s["ttft_ms"]["p95"] == 550
    assert s["input_tokens"] == sum(300 + i + 100 for i in range(6)) and s["output_tokens"] == 6 * 120
    assert s["confirmation_rate"] == pytest.approx(1 / 6, abs=1e-3) and s["correction_rate"] == pytest.approx(1 / 6, abs=1e-3) and s["retries"] == 3 and s["stt_confidence_avg"] == 0.8
    assert s["cost_usd"] > 0 and s["truncated"] is False


async def test_time_window_filters(portal):
    seed(portal, n=3)
    old = time.time() - 40 * 86400
    seed_old = portal.app[STORE]._conn.execute("UPDATE ai_requests SET created_at = ? WHERE id = 'req_seed0'", (old,))
    assert (await get(portal, "/api/dev/summary", "viewer"))[1]["requests"] == 2
    assert (await get(portal, f"/api/dev/summary?from={old - 1}&to={old + 1}", "viewer"))[1]["requests"] == 1
    assert (await get(portal, "/api/dev/summary?from=garbage", "viewer"))[0] == 200                  # bad input falls back to the default window


async def test_request_list_filters_paging_and_shape(portal):
    seed(portal, n=6)
    status, out = await get(portal, "/api/dev/requests?page_size=2&page=1")
    assert status == 200 and out["total"] == 6 and out["page"] == 1 and len(out["items"]) == 2
    assert set(out["items"][0]) >= {"id", "created_at", "user_id", "tenant_id", "thread_id", "channel", "language", "status", "model", "provider", "input_tokens", "output_tokens", "ttft_ms", "total_ms", "retries"}
    assert (await get(portal, "/api/dev/requests?status=error"))[1]["total"] == 1
    assert (await get(portal, "/api/dev/requests?language=ur"))[1]["total"] == 3 and (await get(portal, "/api/dev/requests?channel=voice"))[1]["total"] == 2
    assert (await get(portal, "/api/dev/requests?user=u-ali"))[1]["total"] == 3 and (await get(portal, "/api/dev/requests?model=nothing"))[1]["total"] == 0
    assert (await get(portal, "/api/dev/requests?status=x'%20OR%201=1--"))[1]["total"] == 0           # filters are bound parameters
    assert (await get(portal, "/api/dev/requests?page_size=100000&page=-5"))[0] == 200


async def test_request_detail_shows_every_call_and_the_config(portal):
    seed(portal, n=3)
    d = (await get(portal, "/api/dev/requests/req_seed2"))[1]
    assert [c["component"] for c in d["calls"]] == ["interpreter", "composer", "interpreter"] and d["calls"][2]["status"] == "error" and d["calls"][2]["retries"] == 2
    assert d["config"] == {"provider": "openai", "model": "gpt-4o-mini", "temperature": 0.2, "prompt_version": "abc123"} and d["memory_used"] == ["mem_2"] and d["memory_ms"] == 4
    assert (await get(portal, "/api/dev/requests/nope"))[0] == 404


async def test_usage_by_user_model_and_component(portal):
    seed(portal, n=6)
    users = (await get(portal, "/api/dev/usage/users", "viewer"))[1]["items"]
    assert {u["user_id"] for u in users} == {"u-ali", "u-bilal"} and sum(u["requests"] for u in users) == 6 and users[0]["tenant"] == "Bilal Medical"
    models = (await get(portal, "/api/dev/usage/models", "viewer"))[1]["items"]
    assert models[0]["model"] == "gpt-4o-mini" and models[0]["calls"] == 14 and models[0]["errors"] == 1 and models[0]["retries"] == 3
    comps = {c["component"]: c for c in (await get(portal, "/api/dev/usage/components", "viewer"))[1]["items"]}
    assert comps["memory_manager"]["calls"] == 1 and comps["memory_manager"]["input_tokens"] == 400 and comps["interpreter"]["calls"] == 7 and comps["composer"]["calls"] == 6
    assert (await get(portal, "/api/dev/usage/nothing", "viewer"))[0] == 404


async def test_per_user_tokens_are_separated_into_memory_and_compaction(portal):
    seed(portal, n=3)
    users = {u["user_id"]: u for u in (await get(portal, "/api/dev/usage/users", "viewer"))[1]["items"]}
    assert users["u-ali"]["memory_tokens"] == 490 and users["u-bilal"]["memory_tokens"] == 0


async def test_performance_and_errors(portal):
    seed(portal, n=6)
    perf = (await get(portal, "/api/dev/performance", "viewer"))[1]
    assert perf["metrics"]["total"]["count"] == 6 and perf["metrics"]["total"]["max"] == 2000 and perf["metrics"]["memory"]["p50"] == 4
    assert perf["api_latency_by_component"]["interpreter"]["failed"] == 1 and perf["failed_requests"] == 1
    assert {h["retries"]: h["requests"] for h in perf["retry_histogram"]} == {0: 3, 1: 1, 3: 1, 4: 0} or sum(h["requests"] for h in perf["retry_histogram"]) == 6
    errs = (await get(portal, "/api/dev/errors", "viewer"))[1]
    assert errs["call_errors"][0]["component"] == "interpreter" and errs["call_errors"][0]["count"] == 1 and errs["call_errors"][0]["sample_request_ids"] == ["req_seed2"]


async def test_timeseries(portal):
    seed(portal, n=4)
    for metric in ("requests", "errors", "tokens", "cost", "ttft_p95", "latency_p95"):
        status, out = await get(portal, f"/api/dev/timeseries?metric={metric}&bucket=hour", "viewer")
        assert status == 200 and out["bucket"] == "hour" and out["points"], metric
    assert (await get(portal, "/api/dev/timeseries?metric=requests", "viewer"))[1]["points"][0]["value"] == 4
    assert (await get(portal, "/api/dev/timeseries?metric=requests&from=0", "viewer"))[1]["bucket"] == "day"
    assert (await get(portal, "/api/dev/timeseries?metric=bogus", "viewer"))[0] == 400


async def test_quality_dashboard(portal):
    seed(portal, n=6)
    portal.app[STORE]._conn.execute("INSERT INTO memory_items (id, tenant_id, user_id, layer, key, content, source, created_at, updated_at, helpful, unhelpful, use_count) VALUES ('m1','t','u','semantic','k','c','manager',1,1,3,1,9)")
    portal.app[STORE]._conn.execute("INSERT INTO compaction_runs (id, thread_id, started_at, status, tokens_before, tokens_after, quality_json) VALUES ('c1','t',?,'ok',1000,300,'{\"coverage\":0.9,\"restored_items\":2,\"compression\":3}')", (time.time(),))
    q = (await get(portal, "/api/dev/quality", "viewer"))[1]
    assert q["requests"] == 6 and q["languages"] == {"ur": 3, "en": 3}
    assert q["confidence"]["language"]["count"] == 6 and sum(b["count"] for b in q["confidence"]["language"]["buckets"]) == 6 and q["confidence"]["stt"]["count"] == 2
    assert q["human_in_the_loop"]["confirmations"] == 1 and q["human_in_the_loop"]["reasons"] == {"transcription": 1} and q["human_in_the_loop"]["corrections"] == 1
    assert q["memory"]["effectiveness"] == 0.75 and q["compaction"]["mean_coverage"] == 0.9 and q["compaction"]["items_restored_by_guard"] == 2 and q["compaction"]["mean_reduction"] == 0.7
    assert "ground truth" in q["language_identification_eval"]["note"]
    comp = (await get(portal, "/api/dev/memory/compactions", "viewer"))[1]["items"]
    assert comp[0]["id"] == "c1" and comp[0]["tokens_after"] == 300


async def test_real_pipeline_requests_appear_in_the_portal(portal):
    """No seeding: a real question through the real pipeline shows up with its calls."""
    status, out = await portal.ask("sales today")
    assert status == 200
    row = (await get(portal, f"/api/dev/requests/{out['request_id']}"))[1]
    assert row["status"] == "ok" and row["thread_id"] == out["thread_id"] and row["channel"] == "text" and row["language"] == "en" and row["prompt_version"]
    assert (await get(portal, "/api/dev/summary", "viewer"))[1]["requests"] >= 1


# ------------------------------------------------------------------ settings, evals, developers, stream


async def test_changing_the_logging_mode_takes_effect_is_audited_and_survives_a_restart(portal):
    assert (await get(portal, "/api/dev/settings", "admin"))[1]["log_content"] == "redacted"
    assert (await portal.call("POST", "/api/dev/settings", {"log_content": "loud"}, token=portal.dev["admin"]))[0] == 400
    assert (await portal.call("POST", "/api/dev/settings", {"retention_days": 0}, token=portal.dev["admin"]))[0] == 400
    assert (await portal.call("POST", "/api/dev/settings", {"retention_days": True}, token=portal.dev["admin"]))[0] == 400
    assert (await portal.call("POST", "/api/dev/settings", {}, token=portal.dev["admin"]))[0] == 400
    status, out = await portal.call("POST", "/api/dev/settings", {"log_content": "none", "retention_days": 7}, token=portal.dev["admin"])
    assert status == 200 and out["log_content"] == "none" and out["retention_days"] == 7
    await portal.ask("sales today")
    assert portal.app[STORE]._one("SELECT query FROM ai_requests")["query"] is None                       # the very next request stored no text
    entry = portal.app[STORE]._one("SELECT reason, target FROM dev_audit WHERE action = 'settings.change'")
    assert "none" in entry["target"] and "redacted" in entry["target"]
    reborn = create_app(Settings(db_path=portal.app[STORE].path), llm=FakeLLM())
    assert reborn[TELEMETRY].privacy.log_content == "none" and reborn[TELEMETRY].privacy.retention_days == 7


async def test_developer_accounts(portal):
    admin = portal.dev["admin"]
    assert (await portal.call("POST", "/api/dev/users", {"username": "newdev", "password": "short", "role": "dev_viewer"}, token=admin))[0] == 400
    assert (await portal.call("POST", "/api/dev/users", {"username": "newdev", "password": PASSWORD, "role": "superuser"}, token=admin))[0] == 400
    assert (await portal.call("POST", "/api/dev/users", {"username": "d-admin", "password": PASSWORD, "role": "dev_viewer"}, token=admin))[0] == 409
    status, created = await portal.call("POST", "/api/dev/users", {"username": "newdev", "password": PASSWORD, "role": "dev_analyst"}, token=admin)
    assert status == 201 and created["role"] == "dev_analyst"
    users = (await portal.call("GET", "/api/dev/users", token=admin))[1]["items"]
    assert "password_hash" not in json.dumps(users) and {u["username"] for u in users} >= {"newdev", "d-admin"}
    _, login = await portal.call("POST", "/api/dev/auth/login", {"username": "newdev", "password": PASSWORD}, token="")
    new_id = created["id"]
    assert (await portal.call("POST", f"/api/dev/users/{new_id}/active", {"active": False}, token=admin))[0] == 200
    assert (await portal.call("GET", "/api/dev/me", token=login["token"]))[0] == 401                         # deactivating revokes live sessions at once
    admin_id = next(u["id"] for u in users if u["username"] == "d-admin")
    assert (await portal.call("POST", f"/api/dev/users/{admin_id}/active", {"active": False}, token=admin))[0] == 409   # not yourself
    assert (await portal.call("POST", "/api/dev/users/nope/active", {"active": False}, token=admin))[0] == 404
    assert (await portal.call("POST", f"/api/dev/users/{new_id}/active", {"active": "no"}, token=admin))[0] == 400
    actions = {a["action"] for a in (await portal.call("GET", "/api/dev/audit", token=admin))[1]["items"]}
    assert {"developer.create", "developer.deactivate", "login"} <= actions


async def test_the_last_admin_cannot_be_deactivated(portal):
    admin = portal.dev["admin"]
    second = (await portal.call("POST", "/api/dev/users", {"username": "second-admin", "password": PASSWORD, "role": "dev_admin"}, token=admin))[1]
    _, login = await portal.call("POST", "/api/dev/auth/login", {"username": "second-admin", "password": PASSWORD}, token="")
    first_id = next(u["id"] for u in (await portal.call("GET", "/api/dev/users", token=admin))[1]["items"] if u["username"] == "d-admin")
    assert (await portal.call("POST", f"/api/dev/users/{first_id}/active", {"active": False}, token=login["token"]))[0] == 200
    assert (await portal.call("POST", f"/api/dev/users/{second['id']}/active", {"active": False}, token=login["token"]))[0] == 409   # now they are the last (and it is themselves)


async def test_evals_can_be_started_from_the_portal_and_their_history_is_kept(portal, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    admin = portal.dev["admin"]
    assert (await portal.call("POST", "/api/dev/evals/run", {"mode": "live"}, token=admin))[0] == 400            # no key: refused, nothing run
    assert (await portal.call("POST", "/api/dev/evals/run", {"mode": "weird"}, token=admin))[0] == 400
    status, out = await portal.call("POST", "/api/dev/evals/run", {"mode": "offline"}, token=admin)
    assert status == 202 and out["mode"] == "offline"
    assert (await portal.call("POST", "/api/dev/evals/run", {"mode": "offline"}, token=admin))[0] in (409, 202)
    for _ in range(100):
        listing = (await get(portal, "/api/dev/evals", "viewer"))[1]
        if listing["items"] and not listing["running"]:
            break
        await asyncio.sleep(0.2)
    run = listing["items"][0]
    assert run["mode"] == "offline" and run["cases"] > 50 and run["passed"] == run["cases"] and run["finished_at"]
    detail = (await get(portal, f"/api/dev/evals/{run['id']}", "viewer"))[1]
    assert len(detail["results"]) == run["cases"] and {r["category"] for r in detail["results"]} >= {"language_id", "roman_urdu", "english"}
    assert (await get(portal, "/api/dev/evals/nope", "viewer"))[0] == 404
    assert portal.app[STORE]._one("SELECT COUNT(*) AS n FROM dev_audit WHERE action = 'eval.start'")["n"] >= 1


async def test_the_live_stream_delivers_new_requests(portal):
    async with portal.http.get(portal.url + "/api/dev/stream?interval=0.2", headers={"Authorization": f"Bearer {portal.dev['viewer']}"}) as r:
        assert r.status == 200 and r.headers["Content-Type"].startswith("text/event-stream")
        first = await asyncio.wait_for(r.content.readline(), 5)
        assert first.startswith(b"data: ") and json.loads(first[6:])["items"] == []
        await portal.ask("sales today")
        seen = []
        for _ in range(20):
            line = await asyncio.wait_for(r.content.readline(), 5)
            if line.startswith(b"data: "):
                seen = json.loads(line[6:])["items"]
                if seen:
                    break
        assert seen and seen[0]["status"] == "ok" and "query" not in seen[0]                          # metadata only, never text
    async with portal.http.get(portal.url + "/api/dev/stream", headers={"Authorization": "Bearer nope"}) as r:
        assert r.status == 401

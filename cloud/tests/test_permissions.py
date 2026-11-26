"""docs/PERMISSIONS.md, checked through the real HTTP API: what a screen hides, the server must refuse."""
import pytest
from conftest import FakeLLM, interp
from harness import make_env  # noqa: F401
from test_shopapi import agent

OWNER_ONLY = [("GET", "/api/team"), ("GET", "/api/plan"), ("POST", "/api/settings"), ("POST", "/api/team/invite"), ("POST", "/api/data/export")]
NOT_THE_CASHIER = [("GET", "/api/reports?period=this"), ("GET", "/api/entries?kind=purchases"), ("GET", "/api/entries?kind=expenses"),
                   ("GET", "/api/connections"), ("POST", "/api/stock/adjust"), ("POST", "/api/import/preview"), ("GET", "/api/records/tables/x/export")]


@pytest.mark.parametrize("method,path", OWNER_ONLY + NOT_THE_CASHIER)
async def test_a_cashier_is_refused_by_the_server(make_env, method, path):
    env = await make_env(FakeLLM(), role="salesman")
    status, _ = await env.call(method, path, {} if method == "POST" else None)
    assert status == 403, (method, path, status)


@pytest.mark.parametrize("method,path", OWNER_ONLY)
async def test_the_manager_does_not_get_the_owners_keys(make_env, method, path):
    env = await make_env(FakeLLM(), role="accountant")
    assert (await env.call(method, path, {} if method == "POST" else None))[0] == 403


async def test_reading_roles_still_read_reports_and_me_says_what_each_may_do(make_env):
    for role, expected in (("owner", True), ("accountant", True), ("viewer", True), ("salesman", False)):
        env = await make_env(FakeLLM(), results=agent, role=role)
        assert (await env.call("GET", "/api/reports?period=this"))[0] == (200 if expected else 403), role
        assert ("reports.view" in (await env.call("GET", "/api/me"))[1]["can"]) is expected


async def test_a_cashier_sees_only_their_own_entries_and_no_shop_totals(make_env):
    env = await make_env(FakeLLM(), results=agent, role="salesman")
    owner = await env.login("owner1")
    for token, party in ((owner, "Owner Sale"), (env.token, "Cashier Sale")):
        status, draft = await env.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": party, "amount": 100}}, token=token)
        assert status == 200, draft
        assert (await env.call("POST", f"/api/entries/{draft['id']}/confirm", {}, token=token))[0] == 200
    mine = (await env.call("GET", "/api/daybook"))[1]
    assert [r["party"] for r in mine["in"]] == ["Cashier Sale"] and mine["ownOnly"] and mine["totals"]["sales"] == 100
    assert [r["party"] for r in (await env.call("GET", "/api/entries?kind=sales"))[1]["items"]] == ["Cashier Sale"]
    today = (await env.call("GET", "/api/today"))[1]
    assert today["sales"] is None and today["receivable"] is None
    theirs = (await env.call("GET", "/api/daybook", token=owner))[1]
    assert {r["party"] for r in theirs["in"]} >= {"Owner Sale", "Cashier Sale"}


async def test_the_assistant_will_not_tell_a_cashier_the_shops_sales(make_env):
    env = await make_env(FakeLLM(), role="salesman")
    status, out = await env.ask("sales today")
    assert status == 200 and "not allowed" in out["answer"].lower() or "ijazat" in out["answer"], out
    assert env.queries == []                                                  # nothing was even looked up
    owner = await env.login("owner1")
    status, out = await env.call("POST", "/api/ask", {"question": "sales today"}, token=owner)
    assert out["kind"] == "result" and len(env.queries) == 1

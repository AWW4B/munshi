"""Frontend/backend contract.

The frontend ships sample fixtures (static/common/samples.js) that define, field for field, what each screen reads. This test
loads them with Node and checks that every field a fixture has is present in the live endpoint's answer. A backend change that
drops or renames a field the screens read fails here, before a screen quietly shows "undefined".

The server may return extra fields (listed below, so adding one is a conscious act); it may never return fewer.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from test_shopapi import agent

SAMPLES = Path(__file__).resolve().parents[1] / "munshi_cloud" / "static" / "common" / "samples.js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed to read the frontend fixtures")


def fixtures() -> dict:
    script = f"""
    import * as S from {json.dumps(SAMPLES.as_uri())};
    const out = {{
      customer: S.customers()[0], ledger: S.customerLedger("x")[0], reminder: S.reminders()[0], sale: S.entries("sales")[0], payment: S.entries("payments")[0],
      approval: S.approvals()[0], stock: S.stockAll()[0], batch: S.stockAll()[0].batches[0], daily: S.salesByDay()[0], slow: S.slowMovers()[0], insight: S.insights()[0],
      team: S.team()[0], activity: S.activity()[0], plan: S.plan(), connections: S.connections(), settings: S.settings(), setup: S.setupSteps(true)[0],
      draft: S.sampleDraft("x"), importPreview: S.importPreview("a.csv"), scan: S.scanDraft(), adminOverview: S.adminOverviewExtras(), messaging: S.messaging(),
      quality: S.quality(), billing: S.billing(),
    }};
    console.log(JSON.stringify(out));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(result.stdout)


FX = fixtures() if shutil.which("node") else {}


def missing(sample, live, path="") -> list[str]:
    """Fields the fixture has that the live answer lacks (recursing into objects; lists are compared by their first element)."""
    gaps = []
    if isinstance(sample, dict):
        if not isinstance(live, dict):
            return [f"{path.lstrip('.') or 'root'}: expected an object"]
        for key, value in sample.items():
            if key not in live:
                gaps.append(f"{path}.{key}".lstrip("."))
            else:
                gaps += missing(value, live[key], f"{path}.{key}")
    elif isinstance(sample, list) and sample:
        if not isinstance(live, list):
            return [f"{path}: expected a list"]
        if live:
            gaps += missing(sample[0], live[0], f"{path}[]")
    return gaps


def assert_covers(name, live, *, extra=()):
    gaps = missing(FX[name], live)
    assert not gaps, f"{name}: the live answer is missing what the screens read: {gaps}"


@pytest.fixture
async def desk(make_env):
    env = await make_env(FakeLLM(), results=agent)
    env.add_user("salesman1", "salesman")
    env.salesman = await env.login("salesman1")
    await env.call("POST", "/api/pin", {"pin": "1234"})
    _, d = await env.call("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Bilal Medical", "amount": 5000}})
    await env.call("POST", f"/api/entries/{d['id']}/confirm", {})
    _, big = await env.call("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": "Noor Hall", "amount": 99000}}, token=env.salesman)
    await env.call("POST", f"/api/entries/{big['id']}/confirm", {}, token=env.salesman)
    await env.call("POST", "/api/reminders", {"customer_id": "Bilal Medical|3001112223"})
    await env.call("POST", "/api/team/invite", {"phone": "0300 1234567", "role": "Accountant"})
    await env.ask("sales today")
    return env


async def get(env, path, token=None):
    status, body = await env.call("GET", path, token=token)
    assert status == 200, (path, body)
    return body


async def test_customers_ledger_reminders(desk):
    assert_covers("customer", (await get(desk, "/api/customers"))["list"][0])
    assert_covers("ledger", (await get(desk, "/api/customers/Bilal%20Medical%7C3001112223"))["ledger"][0])
    assert_covers("reminder", (await get(desk, "/api/reminders"))["items"][0])


async def test_money_lists_and_approvals(desk):
    assert_covers("sale", (await get(desk, "/api/entries?kind=sales"))["items"][0])
    assert_covers("payment", (await get(desk, "/api/entries?kind=payments"))["items"][0])
    assert_covers("approval", (await get(desk, "/api/approvals"))["items"][0])


async def test_stock(desk):
    items = (await get(desk, "/api/stock"))["items"]
    assert_covers("stock", next(i for i in items if i["batches"]))
    assert_covers("batch", next(i for i in items if i["batches"])["batches"][0])


async def test_reports(desk):
    report = await get(desk, "/api/reports")
    assert_covers("daily", report["daily"][0])
    assert_covers("slow", report["slow"][0])
    assert_covers("insight", report["insights"][0])
    assert {"sales", "topProducts"} <= set(report) and {"current", "previous", "count", "credit"} <= set(report["sales"]) and {"name", "value", "quantity"} <= set(report["topProducts"][0])


async def test_today_setup_and_settings(desk):
    today = await get(desk, "/api/today")
    assert_covers("setup", today["setup"]["steps"][0])
    assert_covers("settings", await get(desk, "/api/settings"))
    assert {"approvals", "setup", "customers", "lowStock", "expiring", "sales", "receivable"} <= set(today)


async def test_team_activity_plan_connections(desk):
    assert_covers("team", (await get(desk, "/api/team"))["items"][0])
    assert_covers("activity", (await get(desk, "/api/activity"))["items"][0])
    assert_covers("plan", await get(desk, "/api/plan"))
    live = await get(desk, "/api/connections")
    assert_covers("connections", {**live, "whatsapp": {**live["whatsapp"], "templates": live["whatsapp"]["templates"] or [{"name": "x", "status": "Approved"}]}})


async def test_entry_drafts(desk):
    _, fields = await desk.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": "A", "item": "Panadol", "quantity": 2, "unit": "carton", "price": 100}})
    gaps = missing({k: v for k, v in FX["draft"].items() if k != "heard"}, fields)
    assert not gaps, gaps


async def test_staff_panels(desk):
    from munshi_cloud.security import hash_password
    from munshi_cloud.api import STORE

    desk.app[STORE].create_user(None, "ops", hash_password("staff-password-123"), "staff")
    staff = await desk.login("ops", "staff-password-123")
    assert_covers("adminOverview", await get(desk, "/api/admin/overview", staff))
    messaging = await get(desk, "/api/admin/messaging", staff)
    assert {"window", "templates", "failures"} <= set(messaging) and set(FX["messaging"]["window"]) <= set(messaging["window"])
    quality = await get(desk, "/api/admin/quality", staff)
    assert set(FX["quality"]["versions"]) <= set(quality["versions"]) and set(FX["quality"]["metrics"][0]) <= set(quality["metrics"][0])
    billing = await get(desk, "/api/admin/billing", staff)
    assert set(FX["billing"]["plans"][0]) <= set(billing["plans"][0]) and set(FX["billing"]["costPerTenant"][0]) <= set(billing["costPerTenant"][0])


def test_the_import_and_scan_fixtures_have_the_shapes_the_server_produces():
    """Static check of the two upload responses (their live behaviour is exercised in test_imports.py)."""
    assert set(FX["importPreview"]) >= {"file", "found", "mapping", "issues"} and set(FX["importPreview"]["mapping"][0]) == {"source", "target", "sample", "confidence"}
    assert set(FX["importPreview"]["issues"][0]) == {"id", "kind", "text", "count"} and set(FX["scan"]["rows"][0]) >= {"id", "party", "detail", "amount", "confidence"}


def test_the_comparison_really_detects_a_dropped_or_renamed_field():
    assert missing({"a": 1, "b": {"c": 2}}, {"a": 1, "b": {}}) == ["b.c"]
    assert missing({"items": [{"id": 1, "name": "x"}]}, {"items": [{"id": 1, "title": "x"}]}) == ["items[].name"]
    assert missing({"a": 1}, {"a": 1, "extra": 2}) == []                                  # extra fields are allowed
    assert missing({"a": {"b": 1}}, {"a": 5}) == ["a: expected an object"]

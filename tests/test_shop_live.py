"""The shop screens' live reads against the real NexoPOS database, through the real POS agent (no fakes between the
endpoint and SQLite). This proves the SQL derived from the NexoPOS mapping template runs against NexoPOS's physical
schema -- its role tables, unit and category lookups, held orders and all -- not only against a fixture shaped like it.
"""

from test_end_to_end import OWNER_PASSWORD, STAFF_PASSWORD, cloud, onboard  # noqa: F401  (cloud is a fixture)

from munshi_agent.pos.agent import PosAgent
from munshi_cloud.api import POS, STORE


async def connected_owner(cloud, shop_db, tmp_path):
    """The shop server's POS agent, pointed at the NexoPOS database the way the owner would point it."""
    staff = await cloud.login("ops", STAFF_PASSWORD)
    shop = await onboard(cloud, staff, "Bilal")
    agent = PosAgent(tmp_path / "agent")
    view = agent.use("file", str(shop_db))
    assert view["template"] == "nexopos", view.get("problems")
    cloud.app[POS].agent = agent
    return agent, await cloud.login(shop["owner"], OWNER_PASSWORD)


async def test_every_screen_read_runs_against_the_real_database(cloud, shop_db, tmp_path):
    agent, owner = await connected_owner(cloud, shop_db, tmp_path)
    try:
        status, today = await cloud.call("GET", "/api/today", owner)
        assert status == 200, today
        assert set(today) == {"pos", "sales", "receivable", "lowStock", "expiring", "customers", "approvals", "setup"} and today["pos"]["state"] == "ok"
        # the headline receivable equals the sum of what the customer list says is owed (two different queries, one truth)
        assert today["receivable"]["total"] > 0
        assert abs(today["receivable"]["total"] - sum(c["owed"] for c in today["customers"])) < 1, today["receivable"]
        assert today["setup"]["steps"][0] == {"id": "pc", "label": "Connect your shop computer", "done": True, "route": "settings/connections"}

        status, people = await cloud.call("GET", "/api/customers", owner)
        assert status == 200 and people["list"], people
        first = people["list"][0]
        assert {"id", "name", "phone", "owed", "credit_limit", "due_0_30", "due_31_60", "due_over_60", "last_sale_date", "opted_out", "over_limit", "limit_source", "source"} == set(first)
        assert [c["owed"] for c in people["list"]] == sorted((c["owed"] for c in people["list"]), reverse=True)
        debtor = next(c for c in people["list"] if c["owed"] > 0)

        # the ledger query matches the customer by the exact name the POS spells
        from urllib.parse import quote
        status, ledger = await cloud.call("GET", f"/api/customers/{quote(debtor['id'], safe='')}", owner)
        assert status == 200 and ledger["ledger"], ledger
        assert abs(ledger["ledger"][0]["balance"] - debtor["owed"]) < 1, (ledger["ledger"][0], debtor)        # the running balance ends at what they owe

        status, stock = await cloud.call("GET", "/api/stock", owner)
        assert status == 200 and stock["items"] and set(stock) == {"items", "low", "expiring", "pos"}
        assert all(isinstance(i["quantity"], float) and i["id"] for i in stock["items"])

        status, report = await cloud.call("GET", "/api/reports?period=this", owner)
        assert status == 200 and len(report["daily"]) == 14 and set(report) == {"pos", "sales", "topProducts", "daily", "slow", "insights"}
        assert (await cloud.call("GET", "/api/reports?period=last", owner))[0] == 200

        for kind in ("sales", "purchases", "payments", "expenses"):
            status, money = await cloud.call("GET", f"/api/entries?kind={kind}", owner)
            assert status == 200 and "items" in money, (kind, money)
        sales = (await cloud.call("GET", "/api/entries?kind=sales", owner))[1]["items"]
        assert sales and sales[0]["via"] == "pos" and sales[0]["date"] >= sales[-1]["date"]

        # none of that was a "question": nothing in the quota ledger, and no model was asked anything
        assert cloud.app[STORE]._one("SELECT COUNT(*) AS n FROM query_log")["n"] == 0
        assert agent.chat is None
    finally:
        cloud.app[POS].agent = None


async def test_pos_reads_say_offline_and_munshi_sections_stay_when_there_is_no_agent(cloud, tmp_path):
    staff = await cloud.login("ops", STAFF_PASSWORD)
    shop = await onboard(cloud, staff, "Bilal")                       # onboarded, but no agent has enrolled
    owner = await cloud.login(shop["owner"], OWNER_PASSWORD)
    for path in ("/api/stock", "/api/reports"):
        status, out = await cloud.call("GET", path, owner)
        assert status == 200 and out["pos"]["state"] == "offline" and "offline" in out["pos"]["message"]
    for path in ("/api/today", "/api/customers", "/api/daybook"):                 # what Munshi holds itself still arrives, marked partial
        status, out = await cloud.call("GET", path, owner)
        assert status == 200 and out["pos"]["state"] == "offline", path
    assert (await cloud.call("GET", "/api/settings", owner))[0] == 200            # cloud-held data does not need the shop computer

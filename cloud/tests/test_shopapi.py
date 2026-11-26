"""The shop app's endpoints: cloud-held records (settings, PIN, entries, approvals, limits, stock corrections) and the live reads."""

import json
import time
from datetime import date, datetime, timedelta

import pytest
from conftest import FakeLLM, interp
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud import reads
from munshi_cloud.api import SHOP, STORE
from munshi_cloud.posport import AgentUnavailable
from munshi_protocol import validate_spec

TODAY = reads.shop_today()
CUSTOMERS = [  # name, phone, balance, pos limit, 0-30, 31-60, 60+, last sale
    ("Bilal Medical", "0300-1112223", 82000.0, 100000.0, 20000.0, 30000.0, 32000.0, "2026-11-10"),
    ("Noor Hall", "0321 5550000", 51000.0, 40000.0, 51000.0, 0.0, 0.0, "2026-11-02"),
    ("Walk Cash", None, 0.0, 0.0, 0.0, 0.0, 0.0, None),
]
CUSTOMER_COLS = ["customer_name", "phone", "balance_due", "credit_limit", "due_0_30", "due_31_60", "due_over_60", "last_sale_date"]
STOCK = [  # product, sku, category, unit, qty, low level, is_low, price
    ("Panadol 500mg", "MBS-1000", "Pain relief", "carton", 84.0, 20.0, False, 1200.0),
    ("Amoxil 500", "MBS-1007", "Antibiotics", "box", 4.0, 20.0, True, 1750.0),
    ("Old Syrup", "", "Syrups", "bottle", 9.0, 5.0, False, 310.0),
]
STOCK_COLS = ["product_name", "sku", "category_name", "unit_name", "quantity", "low_stock_level", "is_low_stock", "sale_price"]
EXPIRING = [("Amoxil 500", "box", "PR-12", "2026-11-18", 5, 4.0), ("Panadol 500mg", "carton", "PR-10", "2027-03-01", 108, 50.0), ("Amoxil 500", "box", "PR-09", "2026-12-20", 37, 10.0)]
EXPIRING_COLS = ["product_name", "unit_name", "purchase_reference", "expiry_date", "days_to_expiry", "quantity_left"]
POS_SALES = [("S-2480", "2026-11-12", "Bilal Medical", "partially_paid", 30000.0, 10000.0, 20000.0), ("S-2479", "2026-11-11", "Bilal Medical", "paid", 5000.0, 5000.0, 0.0),
             ("S-2470", "2026-11-05", "Walk Cash", "paid", 450.0, 450.0, 0.0)]
SALES_COLS = ["order_code", "sale_date", "customer_name", "payment_status", "total", "paid", "due"]
PURCHASES = [(TODAY.isoformat(), "Getz Pharma", "INV-77", 120000.0, "paid"), (TODAY.isoformat(), "Abbott", "INV-78", 40000.0, "unpaid"),
             ((TODAY - timedelta(days=2)).isoformat(), "Getz Pharma", "INV-70", 9000.0, "paid")]
PURCHASE_COLS = ["purchase_date", "supplier_name", "invoice_reference", "value", "payment_status"]


def result(columns, rows):
    return {"columns": columns, "rows": [list(r) for r in rows], "truncated": False, "elapsed_ms": 3}


def _ok(row, filters):
    for f in filters:
        value = f["value"]
        if isinstance(value, dict):
            continue
        cell = row[f["column"]]
        op = f["op"]
        if op == "=" and cell != value or op == ">" and not (cell is not None and cell > value) or op == "<=" and not (cell is not None and cell <= value):
            return False
    return True


def table(cols, rows, spec):
    named = [dict(zip(cols, r)) for r in rows]
    picked = [r for r in named if _ok(r, spec["filters"])]
    for item in reversed(spec["order_by"]):
        picked.sort(key=lambda r: (r[item["field"]] is None, r[item["field"]]), reverse=item["dir"] == "desc")
    out = [s["as"] for s in spec["select"]]
    return result(out, [[r[c["column"]] for c in spec["select"]] for r in picked[: spec["limit"]]])


def agent(spec):
    """A stand-in shop computer: answers each structured spec from the fixture tables above."""
    ds, aliases = spec["dataset"], [s["as"] for s in spec["select"]]
    if ds == "sales" and aliases == ["total_sales", "number_of_sales", "on_credit"]:
        relative = spec["filters"][0]["value"]["relative"]
        return result(aliases, [{"today": [24000.0, 7, 9000.0], "start_of_month": [310000.0, 40, 90000.0], "start_of_last_month": [500000.0, 60, 100000.0]}[relative]])
    if ds == "sales" and aliases == ["total_sales", "number_of_sales"]:          # last month, same days as this month so far
        assert [f["value"]["relative"] for f in spec["filters"]] == ["start_of_last_month", "start_of_last_month"]
        return result(aliases, [[200000.0, 30]])
    if ds == "purchases":
        return table(PURCHASE_COLS, PURCHASES, spec)
    if ds == "sales" and aliases == ["sale_date", "value"]:
        return result(aliases, [[(TODAY - timedelta(days=1)).isoformat(), 20000.0], [(TODAY - timedelta(days=3)).isoformat(), 5000.0]])
    if ds == "sales" and aliases == SALES_COLS:
        return table(SALES_COLS, POS_SALES, spec)
    if ds == "sales" and aliases == ["order_code", "sale_date", "total", "paid", "due"]:
        return table(SALES_COLS, POS_SALES, spec)
    if ds == "customer_balances" and "total_owed" in aliases:
        return result(aliases, [[133000.0, 32000.0]])
    if ds == "customer_balances":
        return table(CUSTOMER_COLS, CUSTOMERS, spec)
    if ds == "stock":
        return table(STOCK_COLS, STOCK, spec)
    if ds == "expiring_stock":
        return table(EXPIRING_COLS, EXPIRING, spec)
    if ds == "sale_items" and aliases == ["product_name", "sales_value", "quantity_sold"]:
        return result(aliases, [["Panadol 500mg", 482000.0, 402.0], ["Augmentin 625", 391000.0, 75.0]])
    if ds == "sale_items" and aliases == ["product_name", "last_sold"]:
        return result(aliases, [["Panadol 500mg", (TODAY - timedelta(days=1)).isoformat()], ["Amoxil 500", (TODAY - timedelta(days=45)).isoformat()]])
    raise AssertionError(f"the fake shop computer was asked something unexpected: {spec}")


@pytest.fixture
async def shop(make_env):
    env = await make_env(FakeLLM(), results=agent)
    env.add_user("accountant1", "accountant"), env.add_user("salesman1", "salesman"), env.add_user("viewer1", "viewer")
    env.tokens = {role: await env.login(f"{role}1") for role in ("accountant", "salesman", "viewer")} | {"owner": env.token}
    return env


KEYS_CUSTOMER = {"id", "name", "phone", "owed", "credit_limit", "due_0_30", "due_31_60", "due_over_60", "last_sale_date", "opted_out", "over_limit", "limit_source", "source"}


# ------------------------------------------------------------------ every spec the cloud sends is valid


def test_every_read_spec_passes_the_protocol_validator():
    specs = [reads.spec_customers(), reads.spec_ledger("Bilal Medical"), reads.spec_stock(), reads.spec_expiring(), reads.spec_sales_list(), reads.spec_purchases_list(),
             reads.spec_top_products("this"), reads.spec_top_products("last"), reads.spec_daily_sales(), reads.spec_last_sold(), reads.spec_phone("X"),
             reads.spec_sales_on(TODAY), reads.spec_purchases_on(TODAY), *(reads.spec_sales_same_days_last_month(date(2026, m, d)) for m, d in ((3, 31), (1, 1), (11, 17))),
             *(reads.catalogue_spec(q) for q in ("sales_today", "total_receivables", "low_stock", "expiring_soon", "sales_this_month", "sales_last_month"))]
    for spec in specs:
        assert validate_spec(spec)["dataset"]


def test_a_customer_name_in_a_spec_is_data_not_syntax():
    spec = validate_spec(reads.spec_ledger("x' OR 1=1 --"))
    assert spec["filters"][0]["value"] == "x' OR 1=1 --" and spec["filters"][0]["op"] == "="


# ------------------------------------------------------------------ settings and PIN


async def test_settings_defaults_and_nested_merge(shop):
    status, s = await shop.call("GET", "/api/settings")
    assert status == 200 and s["approvalLimit"] == 50000 and s["pinSet"] is False and s["reminders"]["quietFrom"] == "21:00" and s["undoMinutes"] == 10
    status, s = await shop.call("POST", "/api/settings", {"shopName": "Bilal Medical Store", "reminders": {"maxPerWeek": 3, "bogus": 1}, "alerts": {"lowStock": False},
                                                         "evil": "x", "approvalLimit": "lots", "city": 5, "retention": "forever"})
    assert status == 200 and s["shopName"] == "Bilal Medical Store" and s["reminders"]["maxPerWeek"] == 3 and s["reminders"]["quietFrom"] == "21:00"
    assert s["alerts"] == {"lowStock": False, "creditLimit": True, "overdue": True, "expiry": True}
    assert "evil" not in s and "bogus" not in s["reminders"] and s["approvalLimit"] == 50000 and s["city"] == "" and s["retention"] == "7days"
    assert (await shop.call("GET", "/api/settings"))[1]["shopName"] == "Bilal Medical Store"
    assert shop.app[STORE]._one("SELECT action FROM audit_log WHERE action = 'settings.update'")


async def test_only_the_owner_changes_settings_but_everyone_can_read_them(shop):
    for role in ("accountant", "salesman", "viewer"):
        assert (await shop.call("POST", "/api/settings", {"shopName": "x"}, token=shop.tokens[role]))[0] == 403
        assert (await shop.call("GET", "/api/settings", token=shop.tokens[role]))[0] == 200


async def test_settings_are_per_tenant(shop):
    await shop.call("POST", "/api/settings", {"shopName": "Mine"})
    _, other = await shop.other_tenant()
    assert (await shop.call("GET", "/api/settings", token=other))[1]["shopName"] == ""


async def test_pin_lifecycle(shop):
    assert (await shop.call("POST", "/api/pin", {"pin": "12"}))[0] == 400
    assert (await shop.call("POST", "/api/pin", {"pin": "abcd"}))[0] == 400
    assert (await shop.call("POST", "/api/pin", {"pin": 1234}))[0] == 400
    assert (await shop.call("POST", "/api/pin", {"pin": "1234"}))[0] == 200
    assert (await shop.call("GET", "/api/settings"))[1]["pinSet"] is True
    assert (await shop.call("GET", "/api/settings", token=shop.tokens["accountant"]))[1]["pinSet"] is True    # the tenant's owner PIN is what counts
    assert (await shop.call("POST", "/api/pin", {"pin": "5678"}))[0] == 403                                  # changing needs the current PIN
    assert (await shop.call("POST", "/api/pin", {"pin": "5678", "current_pin": "0000"}))[0] == 403
    assert (await shop.call("POST", "/api/pin", {"pin": "5678", "current_pin": "1234"}))[0] == 200
    assert (await shop.call("POST", "/api/pin", {"pin": "1111"}, token=shop.tokens["accountant"]))[0] == 403
    stored = shop.app[STORE]._one("SELECT pin_hash FROM owner_pins")["pin_hash"]
    assert "5678" not in stored and stored.startswith("scrypt$")


async def test_pin_lockout_after_five_wrong_tries(shop):
    await shop.call("POST", "/api/pin", {"pin": "1234"})
    for _ in range(5):
        assert (await shop.call("POST", "/api/customers/Bilal%20Medical%7C3001112223/credit-limit", {"limit": 1000, "pin": "0000"}))[0] == 403
    status, out = await shop.call("POST", "/api/customers/Bilal%20Medical%7C3001112223/credit-limit", {"limit": 1000, "pin": "1234"})
    assert status == 423 and "15 minutes" in out["error"]                                                    # even the right PIN is refused while locked


# ------------------------------------------------------------------ entries, approvals, undo


def fields(**over):
    return {"fields": {"type": "sale", "party": "Rehman Medicos", "item": "Panadol", "quantity": "20", "unit": "carton", "price": "1200", **over}}


async def test_fill_in_drafts_for_every_kind(shop):
    status, d = await shop.call("POST", "/api/entries/draft", fields())
    assert status == 200 and d["kind"] == "Sale" and d["total"] == 24000.0 and d["lines"] == [{"product": "Panadol", "quantity": 20.0, "unit": "carton", "price": 1200.0}]
    assert d["id"].startswith("ent_") and "Rs 24,000" in d["spoken"] and d["on_credit"] is False
    for body, kind, total in [(fields(type="purchase", party="Indus"), "Purchase", 24000.0),
                              ({"fields": {"type": "payment", "party": "Rehman Medicos", "amount": "5000", "method": "JazzCash"}}, "Payment received", 5000.0),
                              ({"fields": {"type": "paid", "party": "Indus", "amount": 66000}}, "Payment made", 66000.0),
                              ({"fields": {"type": "expense", "note": "Electricity bill", "amount": "31400"}}, "Expense", 31400.0)]:
        status, d = await shop.call("POST", "/api/entries/draft", body)
        assert status == 200 and d["kind"] == kind and d["total"] == total, (body, d)
    stored = shop.app[STORE]._one("SELECT status, source, note FROM entries WHERE kind = 'payment_received'")
    assert stored["status"] == "draft" and stored["source"] == "form" and stored["note"] == "JazzCash"


@pytest.mark.parametrize("body, status", [
    ({"fields": {"type": "stock", "item": "x"}}, 422), ({"fields": {"type": "wizard"}}, 422), ({"fields": {"type": "expense"}}, 422),
    ({"fields": {"type": "sale", "item": "Panadol", "quantity": "2"}}, 422), ({"fields": {"type": "payment", "amount": "-5"}}, 400),
    ({"fields": {"type": "payment", "amount": "lots"}}, 400), ({"fields": {"type": "payment", "amount": 10**12}}, 400), ({}, 400), ({"text": "  "}, 400),
])
async def test_draft_validation(shop, body, status):
    assert (await shop.call("POST", "/api/entries/draft", body))[0] == status


async def test_a_sentence_becomes_a_draft_through_the_model(make_env):
    entry = {"kind": "sale", "party": "Rehman Medicos", "amount": 0, "on_credit": True, "note": "", "items": [{"product": "Panadol", "quantity": 20, "unit": "carton", "price": 1200}]}
    llm = FakeLLM(interpretation=interp(language="ur", intent="entry", action="none", entry=entry))
    env = await make_env(llm, results=agent)
    status, d = await env.call("POST", "/api/entries/draft", {"text": "Rehman Medicos ko 20 carton Panadol 1200 rupay carton udhaar par diye"})
    assert status == 200 and d["total"] == 24000.0 and d["on_credit"] is True and d["party"] == "Rehman Medicos"
    assert "record an entry" in json.dumps(llm.calls[0]["messages"])                                         # the form tells the model what to expect
    assert env.app[STORE]._one("SELECT channel FROM ai_requests")["channel"] == "form"


async def test_a_sentence_that_is_not_a_transaction_is_422_with_the_models_question(make_env):
    llm = FakeLLM(interpretation=interp(language="en", intent="clarify", action="none", reply="Who was it sold to?"))
    env = await make_env(llm, results=agent)
    status, out = await env.call("POST", "/api/entries/draft", {"text": "sold some panadol"})
    assert status == 422 and out["error"] == "Who was it sold to?"
    off = await make_env(FakeLLM(enabled=False), results=agent)
    status, out = await off.call("POST", "/api/entries/draft", {"text": "sold some panadol"})
    assert status == 422 and "Fill in" in out["error"]                                                       # 422, so the app does not mistake it for "endpoint missing"


async def draft_id(env, token=None, amount=24000, party="Rehman Medicos"):
    _, d = await env.call("POST", "/api/entries/draft", {"fields": {"type": "payment", "party": party, "amount": amount}}, token=token)
    return d["id"]


async def test_confirm_then_undo_within_the_window(shop):
    entry = await draft_id(shop, amount=5000)
    assert (await shop.call("POST", f"/api/entries/{entry}/confirm", {}))[1] == {"ok": True, "status": "confirmed"}
    assert (await shop.call("POST", f"/api/entries/{entry}/confirm", {}))[0] == 409                           # already handled
    assert (await shop.call("POST", f"/api/entries/{entry}/undo", {}))[0] == 200
    assert (await shop.call("POST", f"/api/entries/{entry}/undo", {}))[0] == 409                              # only a saved entry can be undone
    entry2 = await draft_id(shop)
    await shop.call("POST", f"/api/entries/{entry2}/confirm", {})
    with shop.app[STORE]._tx() as c:
        c.execute("UPDATE entries SET confirmed_at = ? WHERE id = ?", (time.time() - 11 * 60, entry2))
    status, out = await shop.call("POST", f"/api/entries/{entry2}/undo", {})
    assert status == 409 and "passed" in out["error"]
    assert {r["action"] for r in shop.app[STORE]._all("SELECT action FROM audit_log")} >= {"entry.confirm", "entry.undo"}


async def test_a_draft_that_is_never_confirmed_never_appears_in_the_lists(shop):
    await draft_id(shop)
    assert (await shop.call("GET", "/api/entries?kind=payments"))[1]["items"] == []


async def test_a_salesman_above_the_limit_waits_for_the_owner(shop):
    await shop.call("POST", "/api/settings", {"approvalLimit": 10000})
    big = await draft_id(shop, token=shop.tokens["salesman"], amount=54000)
    small = await draft_id(shop, token=shop.tokens["salesman"], amount=500)
    assert (await shop.call("POST", f"/api/entries/{big}/confirm", {}, token=shop.tokens["salesman"]))[1]["status"] == "awaiting_approval"
    assert (await shop.call("POST", f"/api/entries/{small}/confirm", {}, token=shop.tokens["salesman"]))[1]["status"] == "confirmed"
    status, out = await shop.call("GET", "/api/approvals")
    item = out["items"][0]
    assert status == 200 and len(out["items"]) == 1 and set(item) == {"id", "by", "text", "party", "amount", "limit", "detail", "when"}
    assert item["id"] == big and item["by"] == "salesman1" and item["amount"] == 54000.0 and item["limit"] == 10000
    assert [i["status"] for i in (await shop.call("GET", "/api/entries?kind=payments"))[1]["items"] if i["total"] == 54000.0] == ["Waiting for approval"]
    for role in ("salesman", "accountant", "viewer"):
        assert (await shop.call("POST", f"/api/approvals/{big}", {"decision": "approve"}, token=shop.tokens[role]))[0] == 403
    assert (await shop.call("POST", f"/api/approvals/{big}", {"decision": "maybe"}))[0] == 400
    assert (await shop.call("POST", f"/api/approvals/{big}", {"decision": "approve"}))[0] == 200
    assert (await shop.call("GET", "/api/approvals"))[1]["items"] == []
    assert (await shop.call("POST", f"/api/approvals/{big}", {"decision": "approve"}))[0] == 404              # nothing left waiting under that id
    other = await draft_id(shop, token=shop.tokens["salesman"], amount=99000)
    await shop.call("POST", f"/api/entries/{other}/confirm", {}, token=shop.tokens["salesman"])
    assert (await shop.call("POST", f"/api/approvals/{other}", {"decision": "reject"}))[0] == 200
    assert shop.app[STORE]._one("SELECT status FROM entries WHERE id = ?", (other,))["status"] == "rejected"


async def test_viewers_cannot_record_anything(shop):
    for path, body in [("/api/entries/draft", fields()), ("/api/stock/adjust", {"product_id": "x", "change": 1}), ("/api/entries/ent_x/confirm", {}), ("/api/entries/ent_x/undo", {})]:
        assert (await shop.call("POST", path, body, token=shop.tokens["viewer"]))[0] == 403


async def test_nothing_is_reachable_across_tenants(shop):
    entry = await draft_id(shop)
    _, other = await shop.other_tenant()
    for path in (f"/api/entries/{entry}/confirm", f"/api/entries/{entry}/undo"):
        assert (await shop.call("POST", path, {}, token=other))[0] == 404
    assert (await shop.call("GET", "/api/approvals", token=other))[1]["items"] == []
    await shop.call("POST", f"/api/entries/{entry}/confirm", {})
    assert (await shop.call("GET", "/api/entries?kind=payments", token=other))[1]["items"] == []
    assert shop.app[STORE]._one("SELECT status FROM entries WHERE id = ?", (entry,))["status"] == "confirmed"


# ------------------------------------------------------------------ customers, credit limits, ledger


async def test_customers_shape_ids_and_opt_out(shop):
    shop.app[SHOP].opt_out(shop.tenant["id"], "923001112223")
    status, out = await shop.call("GET", "/api/customers")
    assert status == 200 and out["partial"] is False and out["pos"] == {"state": "ok", "message": None}
    assert [c["name"] for c in out["list"]] == ["Bilal Medical", "Noor Hall", "Walk Cash"] and {c["source"] for c in out["list"]} == {"pos"}
    bilal, noor, walk = out["list"]
    assert set(bilal) == KEYS_CUSTOMER and bilal["id"] == "Bilal Medical|3001112223" and bilal["owed"] == 82000.0 and bilal["credit_limit"] == 100000.0
    assert bilal["opted_out"] is True and noor["opted_out"] is False and bilal["limit_source"] == "pos"
    assert noor["over_limit"] is True and bilal["over_limit"] is False and walk["credit_limit"] is None and walk["phone"] is None
    assert (bilal["due_0_30"], bilal["due_31_60"], bilal["due_over_60"]) == (20000.0, 30000.0, 32000.0)
    assert shop.app[STORE]._one("SELECT COUNT(*) AS n FROM query_log")["n"] == 0                              # reads are not questions


async def test_credit_limit_needs_the_pin_and_overrides_the_pos_value(shop):
    path = "/api/customers/Bilal%20Medical%7C3001112223/credit-limit"
    assert (await shop.call("POST", path, {"limit": 120000, "pin": "1234"}))[0] == 409                        # no PIN set yet
    await shop.call("POST", "/api/pin", {"pin": "1234"})
    assert (await shop.call("POST", path, {"limit": 120000, "pin": "0000"}))[0] == 403
    assert (await shop.call("POST", path, {"limit": -1, "pin": "1234"}))[0] == 400
    assert (await shop.call("POST", path, {"limit": "lots", "pin": "1234"}))[0] == 400
    for role in ("accountant", "salesman", "viewer"):
        assert (await shop.call("POST", path, {"limit": 1, "pin": "1234"}, token=shop.tokens[role]))[0] == 403
    assert (await shop.call("POST", path, {"limit": 60000, "pin": "1234"}))[0] == 200
    bilal = (await shop.call("GET", "/api/customers"))[1]["list"][0]
    assert bilal["credit_limit"] == 60000.0 and bilal["limit_source"] == "munshi" and bilal["over_limit"] is True    # 82,000 owed against the new 60,000
    assert (await shop.call("GET", "/api/customers", token=(await shop.other_tenant())[1]))[1]["list"][0]["credit_limit"] == 100000.0   # per tenant
    audit = shop.app[STORE]._one("SELECT detail FROM audit_log WHERE action = 'customer.credit_limit'")["detail"]
    assert "60000" in audit and "1234" not in audit                                                           # the PIN is never written down


async def test_ledger_merges_pos_sales_with_munshi_entries_and_keeps_a_running_balance(shop):
    pid = await draft_id(shop, amount=8000, party="Bilal Medical")
    await shop.call("POST", f"/api/entries/{pid}/confirm", {})
    await draft_id(shop, amount=999, party="Bilal Medical")                                                   # an unconfirmed draft must not appear
    status, out = await shop.call("GET", "/api/customers/Bilal%20Medical%7C3001112223")
    ledger = out["ledger"]
    assert status == 200 and [set(r) for r in ledger] == [{"date", "kind", "ref", "debit", "credit", "balance"}] * 3
    assert [r["ref"] for r in ledger][0].startswith("M-") and ledger[0]["kind"] == "Payment received (Munshi)" and ledger[0]["credit"] == 8000.0
    assert [r["ref"] for r in ledger][1:] == ["S-2480", "S-2479"]
    assert ledger[-1]["balance"] == 0.0 and ledger[1]["balance"] == 20000.0 and ledger[0]["balance"] == 12000.0   # 5,000 paid sale, then 30,000 - 10,000, then -8,000


async def test_ledger_for_an_unknown_customer_is_empty_and_the_key_is_not_trusted(shop):
    status, out = await shop.call("GET", "/api/customers/nobody%7C")
    assert status == 200 and out["ledger"] == []


# ------------------------------------------------------------------ stock


async def test_stock_shape_batches_and_pending_corrections(shop):
    assert (await shop.call("POST", "/api/stock/adjust", {"product_id": "MBS-1007|box", "change": -2, "reason": "damaged"}))[0] == 200
    assert (await shop.call("POST", "/api/stock/adjust", {"product_id": "MBS-1007|box", "change": 0}))[0] == 400
    assert (await shop.call("POST", "/api/stock/adjust", {"product_id": "", "change": 1}))[0] == 400
    assert (await shop.call("POST", "/api/stock/adjust", {"product_id": "x", "change": "1"}))[0] == 400
    status, out = await shop.call("GET", "/api/stock")
    assert status == 200 and set(out) == {"items", "low", "expiring", "pos"}
    amox = next(i for i in out["items"] if i["name"] == "Amoxil 500")
    assert set(amox) == {"id", "name", "sku", "category", "unit", "quantity", "low_stock_level", "price", "next_expiry", "batches", "pending_change"}
    assert amox["id"] == "MBS-1007|box" and amox["pending_change"] == -2.0 and amox["next_expiry"] == "2026-11-18"
    assert [b["batch"] for b in amox["batches"]] == ["PR-12", "PR-09"] and amox["batches"][0] == {"batch": "PR-12", "expiry": "2026-11-18", "left": 4.0}
    assert next(i for i in out["items"] if i["name"] == "Old Syrup")["id"] == "Old Syrup|bottle" and next(i for i in out["items"] if i["name"] == "Panadol 500mg")["pending_change"] == 0
    assert out["low"]["rows"] == [{"product_name": "Amoxil 500", "unit_name": "box", "quantity": 4.0, "low_stock_level": 20.0}]
    assert [r["product_name"] for r in out["expiring"]["rows"]] == ["Amoxil 500"] and set(out["expiring"]["rows"][0]) == {"product_name", "expiry_date", "days_to_expiry", "quantity_left"}
    other = await shop.other_tenant()
    assert next(i for i in (await shop.call("GET", "/api/stock", token=other[1]))[1]["items"] if i["name"] == "Amoxil 500")["pending_change"] == 0


# ------------------------------------------------------------------ money lists


async def test_sales_list_merges_pos_receipts_and_munshi_entries(shop):
    sale = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": "Noor Hall", "item": "ORS", "quantity": 6, "unit": "carton", "price": 8400}})
    await shop.call("POST", f"/api/entries/{sale[1]['id']}/confirm", {})
    status, out = await shop.call("GET", "/api/entries?kind=sales")
    items = out["items"]
    assert status == 200 and {"id", "date", "party", "detail", "total", "paid", "status", "by", "via"} == set(items[0])
    pos = {i["id"]: i for i in items}
    assert pos["pos-S-2480"]["status"] == "Part paid" and pos["pos-S-2479"]["status"] == "Paid" and pos["pos-S-2480"]["via"] == "pos" and pos["pos-S-2480"]["by"] == "POS"
    mine = next(i for i in items if i["id"] == sale[1]["id"])
    assert mine["party"] == "Noor Hall" and mine["detail"] == "6 carton ORS" and mine["total"] == 50400.0 and mine["status"] == "Paid" and mine["by"] == "owner1" and mine["via"] == "web"
    assert items[0]["date"] >= items[-1]["date"]
    assert (await shop.call("GET", "/api/entries?kind=weird"))[0] == 400


async def test_payments_and_expenses_come_from_munshi_only(shop):
    pay = await draft_id(shop, amount=5000)
    await shop.call("POST", f"/api/entries/{pay}/confirm", {})
    exp = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "expense", "note": "Rent", "amount": 85000}})
    await shop.call("POST", f"/api/entries/{exp[1]['id']}/confirm", {})
    payments = (await shop.call("GET", "/api/entries?kind=payments"))[1]["items"]
    assert [p["party"] for p in payments] == ["Received from Rehman Medicos"] and payments[0]["status"] == "Recorded"
    assert [e["party"] for e in (await shop.call("GET", "/api/entries?kind=expenses"))[1]["items"]] == ["Rent"]


# ------------------------------------------------------------------ today, setup, reports


async def test_today_has_exactly_the_shape_the_screen_reads(shop):
    status, out = await shop.call("GET", "/api/today")
    assert status == 200 and set(out) == {"pos", "sales", "receivable", "lowStock", "expiring", "customers", "approvals", "setup"} and out["pos"]["state"] == "ok"
    assert out["sales"] == {"total": 24000.0, "count": 7, "credit": 9000.0} and out["receivable"] == {"total": 133000.0, "over60": 32000.0}
    assert out["lowStock"]["count"] == 1 and out["lowStock"]["items"][0]["product_name"] == "Amoxil 500"
    assert out["expiring"]["count"] == 1 and out["expiring"]["items"][0]["days_to_expiry"] == 5          # the 37-day lot is outside the 30-day window
    assert {s["id"]: s["done"] for s in out["setup"]["steps"]} == {"pc": False, "wa": False, "team": True, "import": False}   # the fake hub has no live agent
    assert all(set(s) == {"id", "label", "done", "route"} for s in out["setup"]["steps"]) and len(out["customers"]) == 3
    assert shop.app[STORE]._one("SELECT COUNT(*) AS n FROM query_log")["n"] == 0


async def test_dashboard_reads_never_touch_the_question_quota(make_env):
    env = await make_env(FakeLLM(), results=agent, quota=1)
    for path in ("/api/today", "/api/customers", "/api/stock", "/api/reports", "/api/entries?kind=sales"):
        assert (await env.call("GET", path))[0] == 200
    assert (await env.ask("sales today"))[0] == 200                                                           # the one question the plan allows is still available


async def test_reports_this_month(shop):
    status, out = await shop.call("GET", "/api/reports?period=this")
    assert status == 200 and set(out) == {"pos", "sales", "topProducts", "daily", "slow", "insights"}
    assert out["sales"] == {"current": 310000.0, "previous": 500000.0, "sameDaysPrevious": 200000.0, "daysSoFar": TODAY.day, "count": 40, "credit": 90000.0}
    assert out["topProducts"][0] == {"name": "Panadol 500mg", "value": 482000.0, "quantity": 402.0}
    assert len(out["daily"]) == 14 and out["daily"][-1]["date"] == TODAY.isoformat() and out["daily"][-2]["value"] == 20000.0 and out["daily"][-1]["value"] == 0.0   # zero-filled
    assert [s["name"] for s in out["slow"]] == ["Old Syrup", "Amoxil 500"] and out["slow"][0]["days"] == 365 and out["slow"][1]["days"] == 45
    ids = {i["id"] for i in out["insights"]}
    assert {"over-limit", "expiring-week", "low-stock", "same-days"} <= ids                                    # 310,000 against 200,000 over the same days
    same = next(i for i in out["insights"] if i["id"] == "same-days")
    assert same["tone"] == "ok" and "55% more" in same["body"]
    assert all(set(i) == {"id", "tone", "title", "route", "body"} and i["tone"] in {"ok", "warn", "owe"} for i in out["insights"])
    assert next(i for i in out["insights"] if i["id"] == "over-limit")["body"].endswith("The biggest is Noor Hall.")


async def test_reports_last_month_has_no_comparison_and_no_insights(shop):
    out = (await shop.call("GET", "/api/reports?period=last"))[1]
    assert out["sales"]["current"] == 500000.0 and out["sales"]["previous"] is None and out["sales"]["sameDaysPrevious"] is None and out["insights"] == []
    assert (await shop.call("GET", "/api/reports?period=whatever"))[1]["sales"]["current"] == 310000.0       # unknown periods mean "this"


async def test_setup_steps_reflect_what_is_done(shop):
    shop.app[SHOP].invite(shop.tenant["id"], "923001234567", "salesman", "owner", "hash")
    steps = {s["id"]: s["done"] for s in (await shop.call("GET", "/api/setup"))[1]["steps"]}
    assert steps["team"] is True and steps["pc"] is False and steps["wa"] is False and steps["import"] is False


async def test_pos_only_reads_are_200_with_an_offline_state_when_there_is_no_agent(make_env):
    env = await make_env(FakeLLM(), results=lambda spec: AgentUnavailable())
    for path in ("/api/stock", "/api/reports", "/api/entries?kind=sales", "/api/entries?kind=purchases"):
        status, out = await env.call("GET", path)
        assert status == 200 and out["pos"]["state"] == "offline", path
    assert (await env.call("GET", "/api/entries?kind=payments"))[0] == 200                                    # cloud-only lists do not need the shop computer


async def test_today_keeps_munshi_sections_when_the_pos_is_offline(make_env):
    env = await make_env(FakeLLM(), results=lambda spec: AgentUnavailable())
    env.add_user("salesman1", "salesman")
    salesman = await env.login("salesman1")
    big = await draft_id(env, token=salesman, amount=90000)                                                   # over the approval limit: waits for the owner
    await env.call("POST", f"/api/entries/{big}/confirm", {}, token=salesman)
    status, out = await env.call("GET", "/api/today")
    assert status == 200 and out["pos"]["state"] == "offline" and "offline" in out["pos"]["message"]
    assert out["sales"] is None and out["receivable"] is None and out["lowStock"] is None and out["expiring"] is None
    assert len(out["approvals"]["items"]) == 1 and {s["id"] for s in out["setup"]["steps"]} == {"pc", "wa", "team", "import"}


async def test_a_pos_error_is_reported_apart_from_offline(make_env):
    from munshi_cloud.posport import AgentError
    env = await make_env(FakeLLM(), results=lambda spec: AgentError("db_locked", "The POS database is locked."))
    status, out = await env.call("GET", "/api/today")
    assert status == 200 and out["pos"]["state"] == "error" and out["sales"] is None


async def test_customers_come_from_munshi_entries_when_there_is_no_pos(make_env):
    env = await make_env(FakeLLM(), results=lambda spec: AgentUnavailable())
    shop = env.app[SHOP]
    now = time.time()

    def entry(kind, party, total, paid, days_ago):
        e = shop.create_draft(tenant_id=env.tenant["id"], shop_id=env.shop["id"], user_id="u", kind=kind, party=party, lines=[], amount=total,
                              on_credit=paid < total, created_at=now - days_ago * 86400)
        with shop.db._tx() as c:
            c.execute("UPDATE entries SET status = 'confirmed', confirmed_at = ?, paid = ? WHERE id = ?", (now - days_ago * 86400, paid, e["id"]))

    entry("sale", "Rehman Medicos", 30000, 0, 75)             # oldest debt
    entry("sale", "Rehman Medicos", 20000, 0, 40)
    entry("sale", "  rehman   medicos ", 10000, 0, 5)          # same customer, spelt loosely
    entry("payment_received", "Rehman Medicos", 35000, 35000, 2)  # settles the 75-day debt and 5,000 of the 40-day one
    entry("sale", "Walk-in", 500, 500, 1)                       # paid in full
    entry("payment_received", "Advance Ali", 2000, 2000, 1)    # paid before buying: in credit
    entry("sale", "", 999, 0, 1)                                # no name: not a customer
    status, out = await env.call("GET", "/api/customers")
    assert status == 200 and out["partial"] is True and out["pos"]["state"] == "offline"
    by = {c["name"]: c for c in out["list"]}
    assert set(by) == {"Rehman Medicos", "Walk-in", "Advance Ali"} and [c["name"] for c in out["list"]][0] == "Rehman Medicos"
    rehman = by["Rehman Medicos"]
    assert set(rehman) == KEYS_CUSTOMER and rehman["source"] == "munshi" and rehman["id"] == "Rehman Medicos|"
    assert rehman["owed"] == 25000.0 and (rehman["due_0_30"], rehman["due_31_60"], rehman["due_over_60"]) == (10000.0, 15000.0, 0.0)
    assert by["Walk-in"]["owed"] == 0.0 and by["Advance Ali"]["owed"] == -2000.0 and by["Advance Ali"]["last_sale_date"] is None
    ledger = (await env.call("GET", "/api/customers/Rehman%20Medicos%7C"))[1]
    assert ledger["partial"] is True and ledger["ledger"][0]["balance"] == 25000.0                              # Munshi's own rows still make a statement


async def test_munshi_only_customers_join_the_pos_list(shop):
    pay = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": "New Pharmacy", "amount": 7000}})
    await shop.call("POST", f"/api/entries/{pay[1]['id']}/confirm", {})
    names = [c["name"] for c in (await shop.call("GET", "/api/customers"))[1]["list"]]
    assert names[:3] == ["Bilal Medical", "Noor Hall", "Walk Cash"] and "New Pharmacy" in names


def test_local_customer_limits_and_over_limit():
    today = date(2026, 11, 17)
    stamp = datetime(2026, 11, 10).timestamp()
    rows = [{"id": "e1", "kind": "sale", "party": "Zubaida", "total": 300000.0, "paid": 0.0, "created_at": stamp, "confirmed_at": stamp}]
    (z,) = reads.local_customers(rows, {"Zubaida|": 250000.0}, today)
    assert z["over_limit"] is True and z["credit_limit"] == 250000.0 and z["due_0_30"] == 300000.0
    assert reads.local_customers([], {}, today) == []


async def test_status_lists_urgent_states_without_asking_the_pos(shop):
    before = len(shop.queries)
    status, out = await shop.call("GET", "/api/status")
    assert status == 200 and set(out) == {"shopComputer", "approvals", "phonesWaiting", "checkedAt"} and len(shop.queries) == before
    assert out["shopComputer"] == {"online": False} and out["approvals"] == 0
    big = await draft_id(shop, token=shop.tokens["salesman"], amount=90000)
    await shop.call("POST", f"/api/entries/{big}/confirm", {}, token=shop.tokens["salesman"])
    assert (await shop.call("GET", "/api/status"))[1]["approvals"] == 1
    viewer = (await shop.call("GET", "/api/status", token=shop.tokens["viewer"]))[1]
    assert viewer["phonesWaiting"] is None and viewer["approvals"] == 1                                       # only the owner sees phones waiting
    assert (await shop.call("GET", "/api/status", token="bogus"))[0] == 401


async def test_daybook_puts_money_in_against_money_out(shop):
    sale = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "sale", "party": "Noor Hall", "amount": 6000}})
    await shop.call("POST", f"/api/entries/{sale[1]['id']}/confirm", {})
    exp = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "expense", "note": "Electricity", "amount": 4000}})
    await shop.call("POST", f"/api/entries/{exp[1]['id']}/confirm", {})
    paid = await shop.call("POST", "/api/entries/draft", {"fields": {"type": "paid", "party": "Getz Pharma", "amount": 50000}})
    await shop.call("POST", f"/api/entries/{paid[1]['id']}/confirm", {})
    undone = await draft_id(shop, amount=777)
    await shop.call("POST", f"/api/entries/{undone}/confirm", {})
    await shop.call("POST", f"/api/entries/{undone}/undo", {})
    status, out = await shop.call("GET", "/api/daybook")
    assert status == 200 and out["date"] == TODAY.isoformat() and out["partial"] is False and out["pos"]["state"] == "ok"
    assert {r["ref"] for r in out["out"] if r["via"] == "pos"} == {"INV-77", "INV-78"}                         # the purchase from two days ago is not today's
    t = out["totals"]
    assert t["purchases"] == 160000.0 and t["expenses"] == 4000.0 and t["paymentsOut"] == 50000.0 and t["out"] == 214000.0
    assert t["sales"] == 6000.0 and t["paymentsIn"] == 0.0 and t["in"] == 6000.0                               # the undone payment is left out
    assert next(r for r in out["out"] if r["ref"] == "INV-78")["onCredit"] == 40000.0
    assert all(set(r) == {"id", "kind", "party", "ref", "amount", "onCredit", "via", "at", "note"} for r in out["in"] + out["out"])


async def test_daybook_reads_a_past_day_and_refuses_bad_dates(shop):
    past = (TODAY - timedelta(days=2)).isoformat()
    out = (await shop.call("GET", f"/api/daybook?date={past}"))[1]
    assert out["date"] == past and [r["ref"] for r in out["out"]] == ["INV-70"] and out["totals"]["out"] == 9000.0
    for bad in ("tomorrow", "2026-13-01", (TODAY + timedelta(days=1)).isoformat(), "1990-01-01"):
        assert (await shop.call("GET", f"/api/daybook?date={bad}"))[0] == 400, bad


async def test_daybook_still_shows_munshi_entries_when_the_pos_is_offline(make_env):
    env = await make_env(FakeLLM(), results=lambda spec: AgentUnavailable())
    pay = await draft_id(env, amount=1500)
    await env.call("POST", f"/api/entries/{pay}/confirm", {})
    out = (await env.call("GET", "/api/daybook"))[1]
    assert out["partial"] is True and out["pos"]["state"] == "offline" and out["totals"]["paymentsIn"] == 1500.0 and out["totals"]["sales"] == 0.0


async def test_unauthenticated_and_cross_shop_requests(shop):
    for path in ("/api/today", "/api/customers", "/api/stock", "/api/reports", "/api/settings", "/api/approvals", "/api/setup", "/api/entries"):
        assert (await shop.call("GET", path, token="bogus"))[0] == 401
    assert (await shop.call("GET", "/api/today?shop_id=not-mine"))[0] == 404


# ------------------------------------------------------------------ explain


async def test_explain_rewrites_a_sentence_keeping_its_numbers(make_env):
    llm = FakeLLM(explanation={"template": "آپ کی بکری {n0} ہے"})
    env = await make_env(llm, results=agent)
    status, out = await env.call("POST", "/api/explain", {"topic": "sales", "text": "Sales are Rs 24,000 this month", "language": "ur"})
    assert status == 200 and out["text"] == "آپ کی بکری Rs 24,000 ہے"
    assert env.app[STORE]._one("SELECT channel, language FROM ai_requests")["channel"] == "explain"


async def test_explain_without_a_model_is_501_so_the_app_keeps_its_own_text(make_env):
    env = await make_env(FakeLLM(enabled=False), results=agent)
    assert (await env.call("POST", "/api/explain", {"text": "Sales are Rs 24,000"}))[0] == 501
    assert (await env.call("POST", "/api/explain", {"text": ""}))[0] == 400
    assert (await env.call("POST", "/api/explain", {"text": "x" * 801}))[0] == 400


# ------------------------------------------------------------------ a POS without expiry dates still shows its stock and reports


async def test_stock_and_reports_work_when_the_pos_has_no_expiry_batches(make_env):
    from munshi_cloud.posport import AgentError

    def no_expiry(spec):
        if spec["dataset"] == "expiring_stock":
            return AgentError("unavailable", "Stock lots with expiry are not linked to a table yet.")
        return agent(spec)

    env = await make_env(FakeLLM(), results=no_expiry)
    status, out = await env.call("GET", "/api/stock")
    assert status == 200 and out["items"] and out["expiring"]["rows"] == [] and all(i["batches"] == [] for i in out["items"])
    assert (await env.call("GET", "/api/reports"))[0] == 200

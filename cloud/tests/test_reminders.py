import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta

import pytest
from conftest import FakeLLM
from harness import FakeHttp, make_env  # noqa: F401  (fixture)
from munshi_cloud import jobs, reminders
from munshi_cloud.api import MESSAGING, POS, SHOP, STORE
from munshi_cloud.messaging import MetaWhatsApp
from test_messaging import META_ENV, sign
from test_shopapi import CUSTOMERS, agent

TZ = reminders.shop_tz()
BILAL = "Bilal Medical|3001112223"
NOOR = "Noor Hall|3215550000"
NOQUIET = {"reminders": {"quietFrom": "00:00", "quietTo": "00:00"}}      # no quiet hours, so tests do not depend on the time of day


def at(y, mo, d, h, mi=0) -> float:
    return datetime(y, mo, d, h, mi, tzinfo=TZ).timestamp()


# ------------------------------------------------------------------ time rules


def test_parse_send_at():
    now = at(2026, 11, 13, 15, 0)
    assert reminders.parse_send_at(None, now) == now and reminders.parse_send_at("", now) == now
    assert reminders.parse_send_at("tomorrow 10:00", now) == at(2026, 11, 14, 10) and reminders.parse_send_at("Tomorrow 9:05", now) == at(2026, 11, 14, 9, 5)
    assert reminders.parse_send_at("2026-11-20T10:00:00+05:00", now) == at(2026, 11, 20, 10)
    assert reminders.parse_send_at("2026-11-20T10:00:00", now) == at(2026, 11, 20, 10)           # naive times are shop time
    assert reminders.parse_send_at("2020-01-01T10:00:00", now) == now                              # the past means now
    for bad in ("soon", "tomorrow 25:00", 12, "2027-06-01T10:00:00", "tomorrow"):
        with pytest.raises(ValueError):
            reminders.parse_send_at(bad, now)


def test_quiet_hours_cross_midnight():
    assert reminders.clamp_quiet(at(2026, 11, 13, 23), "21:00", "09:00") == at(2026, 11, 14, 9)     # evening: wait for the morning
    assert reminders.clamp_quiet(at(2026, 11, 13, 3), "21:00", "09:00") == at(2026, 11, 13, 9)      # small hours: same morning
    assert reminders.clamp_quiet(at(2026, 11, 13, 12), "21:00", "09:00") == at(2026, 11, 13, 12)    # daytime: untouched
    assert reminders.clamp_quiet(at(2026, 11, 13, 21), "21:00", "09:00") == at(2026, 11, 14, 9)     # the boundary is quiet
    assert reminders.clamp_quiet(at(2026, 11, 13, 9), "21:00", "09:00") == at(2026, 11, 13, 9)      # and so is its end not
    assert reminders.clamp_quiet(at(2026, 11, 13, 13), "12:00", "14:00") == at(2026, 11, 13, 14)    # a daytime window that does not cross midnight
    assert reminders.clamp_quiet(at(2026, 11, 13, 13), "00:00", "00:00") == at(2026, 11, 13, 13)    # equal times: no quiet hours
    assert reminders.clamp_quiet(at(2026, 11, 13, 23), "garbage", "09:00") == at(2026, 11, 13, 23)


def test_when_text_matches_the_screens_style():
    now = at(2026, 11, 13, 15, 20)
    assert reminders.when_text(at(2026, 11, 14, 10), now) == "Tomorrow, 10:00 am" and reminders.when_text(at(2026, 11, 13, 18), now) == "Today, 6:00 pm"
    assert reminders.when_text(at(2026, 11, 20, 10), now) == "20 Nov, 10:00 am"
    assert reminders.when_text(now - 30, now) == "Just now" and reminders.when_text(now - 600, now) == "10 min ago" and reminders.when_text(at(2026, 11, 13, 9), now) == "Today, 9:00 am"
    assert reminders.when_text(at(2026, 11, 11, 9), now) == "2 days ago" and reminders.when_text(at(2026, 11, 12, 9), now) == "1 day ago" and reminders.when_text(at(2026, 10, 1, 9), now) == "1 Oct"


def test_template_rendering_is_plain_substitution():
    out = reminders.render("Salam {name}, Rs {amount} - {shop} {unknown}", "Bilal", 82000, "Munshi")
    assert out == "Salam Bilal, Rs 82,000 - Munshi {unknown}"


# ------------------------------------------------------------------ the endpoints


@pytest.fixture
async def desk(make_env):
    """An owner, a salesman and a viewer, a scripted shop computer, and no WhatsApp provider yet."""
    env = await make_env(FakeLLM(), results=agent)
    env.add_user("salesman1", "salesman"), env.add_user("viewer1", "viewer")
    env.tokens = {"salesman": await env.login("salesman1"), "viewer": await env.login("viewer1")}
    await env.call("POST", "/api/settings", NOQUIET)
    return env


async def configured(make_env, *responses, quiet=True):
    http = FakeHttp(*responses)
    provider = MetaWhatsApp(META_ENV, http)
    env = await make_env(FakeLLM(), results=agent, messaging=provider)
    if quiet:
        await env.call("POST", "/api/settings", NOQUIET)
    env.http_fake, env.provider = http, provider
    return env


async def test_without_whatsapp_a_reminder_is_saved_and_waits_for_setup(desk):
    status, out = await desk.call("POST", "/api/reminders", {"customer_id": BILAL, "message": "", "send_at": None})
    assert status == 201 and out["status"] == "Waiting for WhatsApp setup"
    items = (await desk.call("GET", "/api/reminders"))[1]["items"]
    assert len(items) == 1 and set(items[0]) == {"id", "customer", "amount", "status", "when", "channel", "when_at"}
    assert items[0]["customer"] == "Bilal Medical" and items[0]["amount"] == 82000.0 and items[0]["channel"] == "WhatsApp"
    row = desk.app[STORE]._one("SELECT * FROM reminders")
    assert row["phone"] == "923001112223" and row["message"].startswith("Assalam o alaikum Bilal Medical, aap ki taraf Rs 82,000")    # the default template, filled in


async def test_with_whatsapp_an_immediate_reminder_is_sent_as_the_approved_template(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/settings", {"shopName": "Bilal Medical Store"})
    status, out = await env.call("POST", "/api/reminders", {"customer_id": BILAL, "message": "custom text", "send_at": None})
    assert status == 201 and out["status"] == "Sent"
    sent = env.http_fake.requests[0]["json"]
    assert sent["to"] == "923001112223" and sent["template"]["name"] == "payment_reminder"
    assert [p["text"] for p in sent["template"]["components"][0]["parameters"]] == ["Bilal Medical", "Rs 82,000", "Bilal Medical Store"]
    row = env.app[STORE]._one("SELECT status, provider_id, sent_at, message FROM reminders")
    assert (row["status"], row["provider_id"], row["message"]) == ("sent", "wamid.R1", "custom text") and row["sent_at"]
    log = env.app[STORE]._one("SELECT * FROM messages_log")
    assert log["direction"] == "out" and log["status"] == "sent" and "923001112223" not in json.dumps(dict(log))     # the number is only ever a hash here
    assert env.app[STORE]._one("SELECT action FROM audit_log WHERE action = 'reminder.create'")


async def test_a_provider_failure_is_recorded_as_not_delivered(make_env):
    env = await configured(make_env, (400, {"error": {"message": "Template not approved"}}))
    status, out = await env.call("POST", "/api/reminders", {"customer_id": BILAL, "send_at": None})
    assert status == 201 and out["status"] == "Not delivered"
    assert env.app[STORE]._one("SELECT status FROM reminders")["status"] == "failed"
    assert env.app[STORE]._one("SELECT error FROM reminders")["error"] == "Template not approved"


async def test_a_future_reminder_is_scheduled_not_sent(make_env):
    env = await configured(make_env)
    status, out = await env.call("POST", "/api/reminders", {"customer_id": BILAL, "send_at": "tomorrow 10:00"})
    assert out["status"] == "Scheduled" and env.http_fake.requests == []
    item = (await env.call("GET", "/api/reminders"))[1]["items"][0]
    assert item["when"].startswith("Tomorrow, 10:00 am") and abs(item["when_at"] - reminders.parse_send_at("tomorrow 10:00", time.time())) < 1


async def test_quiet_hours_move_the_send_time(make_env):
    env = await configured(make_env, quiet=False)
    await env.call("POST", "/api/settings", {"reminders": {"quietFrom": "00:00", "quietTo": "23:59"}})     # a window covering nearly the whole day
    status, out = await env.call("POST", "/api/reminders", {"customer_id": BILAL, "send_at": None})
    assert out["status"] == "Scheduled" and env.http_fake.requests == []                                  # "now" is inside quiet hours, so it waits
    assert env.app[STORE]._one("SELECT send_at FROM reminders")["send_at"] > time.time()


@pytest.mark.parametrize("body, status", [({}, 400), ({"customer_id": ""}, 400), ({"customer_id": "x" * 300}, 400), ({"customer_id": BILAL, "send_at": "whenever"}, 400),
                                          ({"customer_id": BILAL, "send_at": "2027-12-01T10:00:00"}, 400), ({"customer_id": "Nobody|"}, 404), ({"customer_id": "Walk Cash|"}, 422)])
async def test_reminder_validation(desk, body, status):
    assert (await desk.call("POST", "/api/reminders", body))[0] == status


async def test_a_customer_who_opted_out_is_never_messaged(desk):
    desk.app[SHOP].opt_out(desk.tenant["id"], "923001112223")
    status, out = await desk.call("POST", "/api/reminders", {"customer_id": BILAL})
    assert status == 409 and "not to be messaged" in out["error"] and desk.app[STORE]._one("SELECT COUNT(*) AS n FROM reminders")["n"] == 0


async def test_the_weekly_cap_is_enforced_per_customer(desk):
    for _ in range(2):
        assert (await desk.call("POST", "/api/reminders", {"customer_id": BILAL}))[0] == 201
    status, out = await desk.call("POST", "/api/reminders", {"customer_id": BILAL})
    assert status == 429 and "2 reminders a week" in out["error"]
    assert (await desk.call("POST", "/api/reminders", {"customer_id": NOOR}))[0] == 201                  # another customer is unaffected
    await desk.call("POST", "/api/settings", {"reminders": {"maxPerWeek": 3}})
    assert (await desk.call("POST", "/api/reminders", {"customer_id": BILAL}))[0] == 201                 # the owner can raise it


async def test_roles_and_tenant_isolation(desk):
    assert (await desk.call("POST", "/api/reminders", {"customer_id": BILAL}, token=desk.tokens["viewer"]))[0] == 403
    assert (await desk.call("POST", "/api/reminders", {"customer_id": BILAL}, token=desk.tokens["salesman"]))[0] == 201
    assert len((await desk.call("GET", "/api/reminders", token=desk.tokens["viewer"]))[1]["items"]) == 1
    _, other = await desk.other_tenant()
    assert (await desk.call("GET", "/api/reminders", token=other))[1]["items"] == []


async def test_the_shop_computer_must_be_online_to_find_the_number(make_env):
    from munshi_cloud.posport import AgentUnavailable

    env = await make_env(FakeLLM(), results=lambda spec: AgentUnavailable())
    assert (await env.call("POST", "/api/reminders", {"customer_id": BILAL}))[0] == 503


# ------------------------------------------------------------------ webhooks


def signed(env, payload, secret="app-secret"):
    raw = json.dumps(payload).encode()
    return raw, {"X-Hub-Signature-256": sign(raw, secret), "Content-Type": "application/json"}


async def post_hook(env, raw, headers):
    async with env.http.post(env.url + "/webhooks/whatsapp", data=raw, headers=headers) as r:
        return r.status


def status_payload(provider_id, status, error=None):
    st = {"id": provider_id, "status": status}
    if error:
        st["errors"] = [{"title": error}]
    return {"entry": [{"changes": [{"value": {"statuses": [st]}}]}]}


async def test_webhook_handshake(make_env):
    env = await configured(make_env)
    async with env.http.get(env.url + "/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "1158201444"}) as r:
        assert r.status == 200 and await r.text() == "1158201444" and r.headers["Content-Type"].startswith("text/plain")
    async with env.http.get(env.url + "/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "x"}) as r:
        assert r.status == 403
    async with env.http.get(env.url + "/webhooks/whatsapp") as r:
        assert r.status == 403


async def test_webhooks_do_not_exist_without_the_meta_provider(desk):
    async with desk.http.get(desk.url + "/webhooks/whatsapp", params={"hub.mode": "subscribe"}) as r:
        assert r.status == 404
    assert await post_hook(desk, b"{}", {}) == 404


async def test_unsigned_or_badly_signed_events_change_nothing(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    raw, _ = signed(env, status_payload("wamid.R1", "delivered"))
    assert await post_hook(env, raw, {"Content-Type": "application/json"}) == 401
    assert await post_hook(env, raw, {"X-Hub-Signature-256": sign(raw, "wrong-secret")}) == 401
    assert await post_hook(env, raw + b" ", {"X-Hub-Signature-256": sign(raw)}) == 401        # the body is signed byte for byte
    assert env.app[STORE]._one("SELECT status FROM reminders")["status"] == "sent"


async def test_delivery_receipts_advance_the_status_and_never_move_it_backwards(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    for incoming, expected in [("delivered", "delivered"), ("read", "read"), ("delivered", "read"), ("sent", "read")]:     # receipts arrive out of order
        assert await post_hook(env, *signed(env, status_payload("wamid.R1", incoming))) == 200
        assert env.app[STORE]._one("SELECT status FROM reminders")["status"] == expected
    assert (await env.call("GET", "/api/reminders"))[1]["items"][0]["status"] == "Read"


async def test_a_failed_receipt_records_the_reason(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    await post_hook(env, *signed(env, status_payload("wamid.R1", "failed", "Number not on WhatsApp")))
    row = env.app[STORE]._one("SELECT status, error FROM reminders")
    assert row["status"] == "failed" and row["error"] == "Number not on WhatsApp"
    assert (await env.call("GET", "/api/reminders"))[1]["items"][0]["status"] == "Not delivered"


async def test_unknown_receipts_and_garbage_are_acknowledged_quietly(make_env):
    env = await configured(make_env)
    assert await post_hook(env, *signed(env, status_payload("wamid.UNKNOWN", "delivered"))) == 200
    raw = b"not json at all"
    assert await post_hook(env, raw, {"X-Hub-Signature-256": sign(raw)}) == 200


@pytest.mark.parametrize("text", ["STOP", "stop", " Stop. ", "BAND", "band", "بند", "روکیں", "bas"])
async def test_a_stop_reply_opts_the_customer_out_for_good(make_env, text):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    inbound = {"entry": [{"changes": [{"value": {"messages": [{"from": "923001112223", "text": {"body": text}}]}}]}]}
    assert await post_hook(env, *signed(env, inbound)) == 200
    status, out = await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    assert status == 409
    customers = (await env.call("GET", "/api/customers"))[1]["list"]
    assert next(c for c in customers if c["name"] == "Bilal Medical")["opted_out"] is True


async def test_other_replies_do_not_opt_out(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.R1"}]}))
    await env.call("POST", "/api/reminders", {"customer_id": BILAL})
    inbound = {"entry": [{"changes": [{"value": {"messages": [{"from": "923001112223", "text": {"body": "kal ada kar dunga, stop karne ki zaroorat nahi"}}]}}]}]}
    await post_hook(env, *signed(env, inbound))
    assert env.app[STORE]._one("SELECT COUNT(*) AS n FROM opt_outs")["n"] == 0


# ------------------------------------------------------------------ jobs


async def test_the_job_sends_due_reminders_and_skips_the_rest(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.A"}]}), (200, {"messages": [{"id": "wamid.B"}]}))
    shop, tid = env.app[SHOP], env.tenant["id"]
    now = time.time()
    for key, name, phone, send_at in [(BILAL, "Bilal Medical", "923001112223", now - 5), (NOOR, "Noor Hall", "923215550000", now - 5), ("Later|", "Later", "923001230000", now + 3600)]:
        shop.add_reminder(tenant_id=tid, user_id="u", key=key, name=name, phone=phone, amount=1000, message="m", language="ur", send_at=send_at, status="scheduled")
    shop.opt_out(tid, "923215550000")                                                                # Noor asked to stop after it was scheduled
    assert await jobs.send_due_reminders(env.app, now) == 1
    states = {r["customer_name"]: r["status"] for r in shop.reminders(tid)}
    assert states == {"Bilal Medical": "sent", "Noor Hall": "opted_out", "Later": "scheduled"} and len(env.http_fake.requests) == 1


async def test_the_job_respects_quiet_hours(make_env):
    env = await configured(make_env, quiet=False)
    await env.call("POST", "/api/settings", {"reminders": {"quietFrom": "00:00", "quietTo": "23:59"}})
    shop, tid = env.app[SHOP], env.tenant["id"]
    shop.add_reminder(tenant_id=tid, user_id="u", key=BILAL, name="Bilal", phone="923001112223", amount=1, message="m", language="ur", send_at=time.time() - 5, status="scheduled")
    assert await jobs.send_due_reminders(env.app) == 0 and env.http_fake.requests == []
    assert shop.reminders(tid)[0]["send_at"] > time.time()


async def test_queued_reminders_go_out_once_whatsapp_is_set_up_but_old_ones_expire(make_env):
    env = await configured(make_env, (200, {"messages": [{"id": "wamid.A"}]}))
    shop, tid = env.app[SHOP], env.tenant["id"]
    fresh = shop.add_reminder(tenant_id=tid, user_id="u", key=BILAL, name="Bilal", phone="923001112223", amount=1, message="m", language="ur", send_at=time.time() - 60, status="waiting_setup")
    old = shop.add_reminder(tenant_id=tid, user_id="u", key=NOOR, name="Noor", phone="923215550000", amount=1, message="m", language="ur", send_at=time.time() - 3 * 86400, status="waiting_setup")
    with env.app[STORE]._tx() as c:
        c.execute("UPDATE reminders SET created_at = ? WHERE id = ?", (time.time() - 3 * 86400, old["id"]))
    assert await jobs.send_due_reminders(env.app) == 1
    states = {r["id"]: (r["status"], r["error"]) for r in shop.reminders(tid)}
    assert states[fresh["id"]][0] == "sent" and states[old["id"]] == ("failed", "WhatsApp was not set up in time")


async def test_the_job_does_nothing_without_a_provider(desk):
    shop, tid = desk.app[SHOP], desk.tenant["id"]
    shop.add_reminder(tenant_id=tid, user_id="u", key=BILAL, name="Bilal", phone="923001112223", amount=1, message="m", language="ur", send_at=time.time() - 5, status="scheduled")
    assert await jobs.send_due_reminders(desk.app) == 0 and shop.reminders(tid)[0]["status"] == "scheduled"


async def test_weekly_reminders_pick_only_customers_over_sixty_days_once_a_day(make_env):
    env = await configured(make_env)
    await env.call("POST", "/api/settings", {"reminders": {"autoWeekly": True}})
    env.app[POS].is_online = _online
    now = at(2026, 11, 13, 10, 30)
    created = await jobs.run_weekly_reminders(env.app, now)
    assert created == 1                                                                              # only Bilal has money owed for over 60 days
    reminder = env.app[SHOP].reminders(env.tenant["id"])[0]
    assert reminder["customer_name"] == "Bilal Medical" and reminder["status"] == "scheduled" and reminder["amount"] == 82000.0 and reminder["phone"] == "923001112223"
    assert await jobs.run_weekly_reminders(env.app, now + 3600) == 0                                 # already ran today
    assert await jobs.run_weekly_reminders(env.app, at(2026, 11, 14, 9, 0)) == 0                     # too early the next morning


async def test_weekly_reminders_respect_opt_out_the_cap_and_the_switch(make_env):
    env = await configured(make_env)
    env.app[POS].is_online = _online
    assert await jobs.run_weekly_reminders(env.app, at(2026, 11, 13, 10, 30)) == 0                    # autoWeekly is off by default
    await env.call("POST", "/api/settings", {"reminders": {"autoWeekly": True, "maxPerWeek": 1}})
    env.app[SHOP].opt_out(env.tenant["id"], "923001112223")
    assert await jobs.run_weekly_reminders(env.app, at(2026, 11, 14, 10, 30)) == 0                    # Bilal opted out
    with env.app[STORE]._tx() as c:
        c.execute("DELETE FROM opt_outs")
    env.app[SHOP].add_reminder(tenant_id=env.tenant["id"], user_id="u", key=BILAL, name="Bilal", phone="923001112223", amount=1, message="m", language="ur",
                               send_at=time.time(), status="sent")
    assert await jobs.run_weekly_reminders(env.app, at(2026, 11, 15, 10, 30)) == 0                    # already reminded this week


async def test_weekly_job_skips_tenants_whose_shop_computer_is_offline(make_env):
    env = await configured(make_env)
    await env.call("POST", "/api/settings", {"reminders": {"autoWeekly": True}})
    assert await jobs.run_weekly_reminders(env.app, at(2026, 11, 13, 10, 30)) == 0                    # the hub has no live agent in this test


async def test_retention_removes_what_is_past_its_time(make_env):
    env = await configured(make_env)
    store = env.app[STORE]
    now = time.time()
    with store._tx() as c:
        c.execute("INSERT INTO session_memory VALUES ('old', 'u', '{}', ?, ?)", (now - 90000, now - 10))
        c.execute("INSERT INTO invites VALUES ('inv1', ?, '923001230000', 'viewer', 'h', 'pending', 'u', ?, ?)", (env.tenant["id"], now - 8 * 86400, now - 86400))
    removed = await jobs.run_retention(env.app, now)
    assert removed["sessions"] == 1 and removed["invites"] == 1
    assert store._one("SELECT status FROM invites")["status"] == "expired"


async def _online(shop_id):
    """The shop computer's POS agent, as if it were connected to a database."""
    return True

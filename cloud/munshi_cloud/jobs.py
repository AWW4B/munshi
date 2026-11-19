"""Background work, as in-process asyncio tasks (docs/blueprint/02 ADR-01: no separate worker for a single-instance pilot).

  every 60 s   send reminders that are due
  every 24 h   purge old request logs, unused memories, expired sessions and invites
  daily 10:00  (shop time) weekly auto-reminders for tenants that turned them on

A tick never raises: it logs and carries on, so one bad row cannot stop the loop. Each job is also a plain function, which is
how the tests run them (no sleeping, no clock games).
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime

from aiohttp import web

from . import quicklogin, reads
from . import logretention
from .api import AICONFIG, ASSISTANT, POS, LOGS, MESSAGING, SHOP, STORE, TELEMETRY
from .posport import AgentError, AgentUnavailable
from .messaging import normalise_phone
from .reminders import WAITING_EXPIRY_S, clamp_quiet, deliver, render, shop_display_name, shop_tz
from .shopdata import customer_key
from munshi_protocol import validate_spec

log = logging.getLogger("munshi.jobs")

JOBS = web.AppKey("jobs_task", asyncio.Task)
TICK_S = 60
RETENTION_EVERY_S = 24 * 3600


async def send_due_reminders(app: web.Application, now: float | None = None) -> int:
    """Send every due reminder. Opted-out numbers are skipped, quiet hours are respected, and with no provider nothing is sent."""
    now = now or time.time()
    shop, provider, store = app[SHOP], app[MESSAGING], app[STORE]
    shop.expire_waiting(now - WAITING_EXPIRY_S)
    if not provider.configured:
        return 0
    sent = 0
    for reminder in shop.due_reminders(now, include_waiting=True):
        tenant_id = reminder["tenant_id"]
        if reminder["phone"] in shop.opted_out(tenant_id):
            shop.update_reminder(reminder["id"], status="opted_out")
            continue
        settings = shop.settings(tenant_id)
        later = clamp_quiet(now, settings["reminders"]["quietFrom"], settings["reminders"]["quietTo"])
        if later > now:
            shop.update_reminder(reminder["id"], status="scheduled", send_at=later)   # try again when quiet hours end
            continue
        shop_row = store.get_shop(reminder["shop_id"]) if reminder["shop_id"] else None
        if await deliver(app, reminder, shop_display_name(app, tenant_id, shop_row)) == "sent":
            sent += 1
    return sent


def _step(name: str, fn, failed=-1):
    """One retention step. A step that fails is logged and reported as `failed`; it never stops the steps after it."""
    try:
        return fn()
    except Exception:  # noqa: BLE001 - one broken table must not stop the others from being purged
        log.exception("retention step %s failed", name)
        return failed


async def run_retention(app: web.Application, now: float | None = None) -> dict:
    now = now or time.time()
    config, store = app[AICONFIG], app[STORE]
    removed = {"requests": _step("requests", lambda: app[TELEMETRY].purge(now)),
               "memories": _step("memories", lambda: app[ASSISTANT].memory.purge(config.privacy.memory_retention_days))}
    # Every other table in the Logs database, each with its own period. See logretention.py for why they differ.
    logs = app.get(LOGS) or store
    removed["logs"] = _step("logs", lambda: logretention.purge(logs, privacy_retention_days=config.privacy.retention_days, now=now))

    def sessions_and_invites() -> tuple[int, int]:
        with store._tx() as c:
            return (c.execute("DELETE FROM session_memory WHERE expires_at < ?", (now,)).rowcount,
                    c.execute("UPDATE invites SET status = 'expired' WHERE status = 'pending' AND expires_at < ?", (now,)).rowcount)

    removed["sessions"], removed["invites"] = _step("sessions", sessions_and_invites, failed=(-1, -1))
    removed["login_links"] = _step("login_links", lambda: quicklogin.purge_expired(store, now))
    return removed


async def run_weekly_reminders(app: web.Application, now: float | None = None) -> int:
    """Once a day after 10:00 shop time: remind customers who owe over 60 days, for tenants with weekly reminders on."""
    now = now or time.time()
    local = datetime.fromtimestamp(now, shop_tz())
    shop, store, hub, provider = app[SHOP], app[STORE], app[POS], app[MESSAGING]
    today_key = f"weekly:{local.date().isoformat()}"
    if local.hour < 10 or shop.get_state(today_key) or not provider.configured:
        return 0
    shop.set_state(today_key, "started")
    created = 0
    for tenant in store.list_tenants():
        if tenant["status"] != "active" or not tenant["shops"]:
            continue
        settings = shop.settings(tenant["id"])
        if not settings["reminders"]["autoWeekly"]:
            continue
        shop_row = tenant["shops"][0]
        if not await hub.is_online(shop_row["id"]):
            continue
        spec = validate_spec(reads.spec_customers())
        spec.pop("output_types")
        try:
            result = await hub.query(shop_row["id"], spec)
        except (AgentUnavailable, AgentError):
            continue
        opted_out, name = shop.opted_out(tenant["id"]), shop_display_name(app, tenant["id"], shop_row)
        for row in reads.rows_as_dicts(result):
            phone = normalise_phone(row.get("phone"))
            key = customer_key(row["customer_name"], row.get("phone"))
            if (reads.num(row.get("due_over_60")) <= 0 or phone is None or phone in opted_out
                    or shop.reminders_since(tenant["id"], key, now - 7 * 86400) >= settings["reminders"]["maxPerWeek"]):
                continue
            amount = reads.num(row["balance_due"])
            owner = shop.owner_id(tenant["id"])
            shop.add_reminder(tenant_id=tenant["id"], user_id=owner or "system", key=key, name=row["customer_name"], phone=phone, amount=amount,
                              message=render(settings["reminders"]["template"], row["customer_name"], amount, name), language="ur",
                              send_at=clamp_quiet(now, settings["reminders"]["quietFrom"], settings["reminders"]["quietTo"]), status="scheduled", shop_id=shop_row["id"])
            created += 1
    shop.set_state(today_key, f"done:{created}")
    return created


async def _loop(app: web.Application) -> None:
    last_retention = 0.0
    # Reminders are the shop's own data. The shared cloud server holds none (its shop tables are never created), so it
    # does not run the reminder jobs at all; they would only fail on a missing table every minute.
    reminder_jobs = () if app[SHOP].role == "cloud" else (("reminders", send_due_reminders), ("weekly", run_weekly_reminders))
    while True:
        await asyncio.sleep(TICK_S)
        for name, job in reminder_jobs:
            try:
                await job(app)
            except Exception:  # noqa: BLE001 - a tick must never kill the loop
                log.exception("job %s failed", name)
        if time.time() - last_retention > RETENTION_EVERY_S:
            try:
                await run_retention(app)
            except Exception:  # noqa: BLE001
                log.exception("retention job failed")
            last_retention = time.time()        # also after a failure: once a day, not once a minute


def setup_jobs(app: web.Application) -> None:
    async def start(app: web.Application) -> None:
        app[JOBS] = asyncio.create_task(_loop(app))

    async def stop(app: web.Application) -> None:
        task = app.get(JOBS)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    app.on_startup.append(start)
    app.on_cleanup.append(stop)

"""Payment reminders: time rules, the reminder endpoints, and the WhatsApp webhooks.

Reminders go out as approved templates (docs/blueprint/02 ADR-12), never as free text, and are never sent to a number that
asked to stop, never more often than the weekly cap, and never inside the owner's quiet hours. With WhatsApp not configured
they are saved as "Waiting for WhatsApp setup" and sent by the job once it is (expiring after 48 hours so an old backlog is
not released in one burst).
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

from . import answers, reads
from .api import MESSAGING, SHOP, TENANT_ROLES, USER
from .messaging import STOP_WORDS, MetaWhatsApp, normalise_phone, phone_ref
from .shopapi import WRITERS, Abort, _audit, _shop, agent_reads, endpoint

MAX_AHEAD_DAYS = 90
WAITING_EXPIRY_S = 48 * 3600
STATUS_LABELS = {"scheduled": "Scheduled", "sent": "Sent", "delivered": "Delivered", "read": "Read", "failed": "Not delivered",
                 "waiting_setup": "Waiting for WhatsApp setup", "opted_out": "Opted out", "cancelled": "Cancelled"}
PROVIDER_STATUS = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed"}
_RANK = {"scheduled": 0, "waiting_setup": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 3}


def shop_tz() -> ZoneInfo | None:
    try:
        return ZoneInfo(os.environ.get("MUNSHI_TIMEZONE", "Asia/Karachi"))
    except ZoneInfoNotFoundError:
        return None


def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, shop_tz())


def parse_send_at(value, now: float) -> float:
    """null or empty = now; "tomorrow HH:MM" and ISO-8601 (naive times are shop time). Past times mean now. Raises ValueError."""
    if value in (None, ""):
        return now
    if not isinstance(value, str):
        raise ValueError("send_at must be a time.")
    text = value.strip()
    match = re.fullmatch(r"tomorrow\s+(\d{1,2}):(\d{2})", text, re.IGNORECASE)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError("That time is not valid.")
        tomorrow = _local(now).date() + timedelta(days=1)
        ts = datetime(tomorrow.year, tomorrow.month, tomorrow.day, hour, minute, tzinfo=shop_tz()).timestamp()
    else:
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            raise ValueError("send_at must be an ISO time or 'tomorrow HH:MM'.") from None
        ts = (parsed if parsed.tzinfo else parsed.replace(tzinfo=shop_tz())).timestamp()
    if ts - now > MAX_AHEAD_DAYS * 86400:
        raise ValueError(f"Reminders can be scheduled up to {MAX_AHEAD_DAYS} days ahead.")
    return max(ts, now)


def clamp_quiet(ts: float, quiet_from: str, quiet_to: str) -> float:
    """If ts falls inside the quiet window (which may cross midnight), move it to when the window ends."""
    try:
        (fh, fm), (th, tm) = (int(x) for x in quiet_from.split(":")), (int(x) for x in quiet_to.split(":"))
    except (ValueError, AttributeError):
        return ts
    t = _local(ts)
    now_min, start, end = t.hour * 60 + t.minute, fh * 60 + fm, th * 60 + tm
    inside = (start <= now_min or now_min < end) if start > end else (start <= now_min < end if start < end else False)
    if not inside:
        return ts
    wake = t.replace(hour=th, minute=tm, second=0, microsecond=0)
    if wake <= t:
        wake += timedelta(days=1)
    return wake.timestamp()


def when_text(ts: float, now: float) -> str:
    """"Tomorrow, 10:00 am", "Today, 3:20 pm", "2 days ago": the style the screen already shows."""
    t, n = _local(ts), _local(now)
    clock = t.strftime("%I:%M %p").lstrip("0").lower()
    if ts > now:
        days = (t.date() - n.date()).days
        return f"Today, {clock}" if days == 0 else f"Tomorrow, {clock}" if days == 1 else f"{t.day} {t.strftime('%b')}, {clock}"
    minutes = int((now - ts) // 60)
    if minutes < 1:
        return "Just now"
    if minutes < 60:
        return f"{minutes} min ago"
    days = (n.date() - t.date()).days
    if days == 0:
        return f"Today, {clock}"
    return f"{days} day{'s' if days != 1 else ''} ago" if days < 14 else f"{t.day} {t.strftime('%b')}"


def render(template: str, name: str, amount: float, shop: str) -> str:
    return template.replace("{name}", name).replace("{amount}", f"{amount:,.0f}").replace("{shop}", shop)


def shop_display_name(request_app, tenant_id: str, shop_row: dict | None) -> str:
    return (request_app[SHOP].settings(tenant_id).get("shopName") or (shop_row or {}).get("name") or "Munshi").strip()


# ================================================================== endpoints


@endpoint(*TENANT_ROLES)
async def list_reminders(request: web.Request) -> web.Response:
    now = time.time()
    items = [{"id": r["id"], "customer": r["customer_name"], "amount": r["amount"] or 0.0, "status": STATUS_LABELS.get(r["status"], r["status"]),
              "when": when_text(r["sent_at"] or r["send_at"], now), "when_at": r["sent_at"] or r["send_at"], "channel": "WhatsApp"}
             for r in request.app[SHOP].reminders(request[USER]["tenant_id"])]
    return web.json_response({"items": items})


@endpoint(*WRITERS)
async def create_reminder(request: web.Request) -> web.Response:
    from .api import _json_body

    body, shop, user = await _json_body(request), request.app[SHOP], request[USER]
    key, message = body.get("customer_id"), str(body.get("message") or "")[:1000]
    if not isinstance(key, str) or not key.strip() or len(key) > 260:
        raise Abort(400, "Choose a customer.")
    now = time.time()
    try:
        send_at = parse_send_at(body.get("send_at"), now)
    except ValueError as exc:
        raise Abort(400, str(exc))
    name = reads.name_from_key(key)
    (found,) = await agent_reads(request, [reads.spec_phone(name)])
    rows = reads.rows_as_dicts(found)
    if not rows:
        raise Abort(404, "That customer was not found in your records.")
    phone = normalise_phone(rows[0].get("phone"))
    if phone is None:
        raise Abort(422, "This customer has no mobile number in your records, so a WhatsApp message cannot be sent.")
    tenant_id, settings = user["tenant_id"], shop.settings(user["tenant_id"])
    if phone in shop.opted_out(tenant_id):
        raise Abort(409, "This customer asked not to be messaged.")
    cap = settings["reminders"]["maxPerWeek"]
    if shop.reminders_since(tenant_id, key, now - 7 * 86400) >= cap:
        raise Abort(429, f"Customers get at most {cap} reminders a week.")
    shop_row = _shop(request)
    shop_name, amount = shop_display_name(request.app, tenant_id, shop_row), reads.num(rows[0].get("balance_due"))
    provider = request.app[MESSAGING]
    quiet = (settings["reminders"]["quietFrom"], settings["reminders"]["quietTo"])
    send_at = clamp_quiet(send_at, *quiet)
    text = message.strip() or render(settings["reminders"]["template"], name, amount, shop_name)
    reminder = shop.add_reminder(tenant_id=tenant_id, user_id=user["id"], key=key, name=name, phone=phone, amount=amount, message=text, language="ur",
                                 send_at=send_at, status="scheduled" if provider.configured else "waiting_setup", shop_id=shop_row["id"])
    if provider.configured and send_at <= now + 5:
        await deliver(request.app, reminder, shop_name)
        reminder = next(r for r in shop.reminders(tenant_id) if r["id"] == reminder["id"])
    _audit(request, "reminder.create", {"customer": name, "status": reminder["status"]})
    return web.json_response({"id": reminder["id"], "status": STATUS_LABELS.get(reminder["status"], reminder["status"])}, status=201)


async def deliver(app: web.Application, reminder: dict, shop_name: str) -> str:
    """Send one reminder through the provider and record the outcome. Returns the new status."""
    shop, provider = app[SHOP], app[MESSAGING]
    amount = answers.format_value(reminder["amount"] or 0.0, "pkr")
    result = await provider.send_reminder(reminder["phone"], reminder["customer_name"], amount, shop_name, reminder.get("language") or "ur")
    status = "sent" if result.ok else "failed"
    shop.update_reminder(reminder["id"], status=status, sent_at=time.time() if result.ok else None, provider_id=result.provider_id or None, error=result.error or None)
    shop.log_message(tenant_id=reminder["tenant_id"], direction="out", phone_ref=phone_ref(reminder["phone"]), provider=provider.name, provider_id=result.provider_id or None,
                     template="reminder", status=status, error=result.error or None)
    return status


# ================================================================== webhooks


async def whatsapp_verify(request: web.Request) -> web.Response:
    provider = request.app[MESSAGING]
    if not isinstance(provider, MetaWhatsApp):
        raise web.HTTPNotFound()
    challenge = provider.verify_subscription(request.query.get("hub.mode", ""), request.query.get("hub.verify_token", ""), request.query.get("hub.challenge", ""))
    if challenge is None:
        return web.Response(status=403, text="Verification failed.")
    return web.Response(text=challenge, content_type="text/plain")


async def whatsapp_events(request: web.Request) -> web.Response:
    """Delivery receipts and inbound replies from Meta. The signature is verified over the raw body before anything is read."""
    provider, shop = request.app[MESSAGING], request.app[SHOP]
    if not isinstance(provider, MetaWhatsApp):
        raise web.HTTPNotFound()
    raw = await request.read()
    if not provider.verify_signature(raw, request.headers.get("X-Hub-Signature-256", "")):
        return web.Response(status=401, text="Bad signature.")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.Response(status=200)                    # signed but unreadable: acknowledge so Meta does not retry forever
    for event in provider.parse_events(payload):
        if event["type"] == "status" and event.get("id") and event.get("status") in PROVIDER_STATUS:
            reminder = shop.reminder_by_provider_id(event["id"])
            new = PROVIDER_STATUS[event["status"]]
            if reminder and _RANK[new] >= _RANK.get(reminder["status"], 0):        # receipts can arrive out of order: never move backwards
                shop.update_reminder(reminder["id"], status=new, error=event.get("error") or None)
        elif event["type"] == "inbound" and STOP_WORDS.match(event.get("text") or ""):
            phone = normalise_phone(event.get("from")) or (event.get("from") or "")
            if phone:
                shop.opt_out(None, phone)
                shop.log_message(tenant_id=None, direction="in", phone_ref=phone_ref(phone), provider="meta", template="stop", status="opted_out")
    return web.Response(status=200)


def add_reminder_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/reminders", list_reminders)
    r.add_post("/api/reminders", create_reminder)
    r.add_get("/webhooks/whatsapp", whatsapp_verify)
    r.add_post("/webhooks/whatsapp", whatsapp_events)

"""WhatsApp reminders and invites behind a provider abstraction.

  MUNSHI_WHATSAPP_PROVIDER = meta (WhatsApp Cloud API, direct) | twilio | none (default: messages are queued, never sent)

Meta Cloud API (needs a Meta Business account, a WhatsApp Business phone number and approved templates):
  WHATSAPP_ACCESS_TOKEN         permanent System User token (whatsapp_business_messaging, whatsapp_business_management)
  WHATSAPP_PHONE_NUMBER_ID      the sending number's id (WhatsApp Manager > API setup)
  WHATSAPP_BUSINESS_ACCOUNT_ID  the WABA id (lists templates for the Connections screen)
  WHATSAPP_APP_SECRET           verifies X-Hub-Signature-256 on webhooks
  WHATSAPP_VERIFY_TOKEN         any long random string; entered again in the webhook settings
  WHATSAPP_GRAPH_VERSION        default v25.0 (the newest in Meta's docs on 13 Nov 2026); versions are retired on a schedule
  WHATSAPP_REMINDER_TEMPLATE    approved utility template; body variables {{1}} customer, {{2}} amount, {{3}} shop
  WHATSAPP_INVITE_TEMPLATE      approved utility template; body variables {{1}} shop, {{2}} one-time code  (optional)
  WHATSAPP_TEMPLATE_LANGUAGE    template language code as approved, e.g. ur or en

Twilio (alternative): TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_FROM (whatsapp:+92...),
  TWILIO_REMINDER_CONTENT_SID, TWILIO_INVITE_CONTENT_SID (approved Content templates).

Business-initiated messages outside the 24-hour customer window must use an approved template, which is why reminders go out
as templates and never as free text. A customer replying STOP / BAND / روکیں is opted out and never messaged again.
Nothing here is exercised against the real services without credentials; tests use scripted fakes only.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field

import aiohttp

from .logsafe import scrub_secrets

log = logging.getLogger("munshi.messaging")

STOP_WORDS = re.compile(r"^\s*(stop|unsubscribe|band|bas|mat bhejo|روکیں|روکو|بند|بس)\s*[.!]?\s*$", re.IGNORECASE)
STATUS_TTL_S = 600
TEMPLATE_TTL_S = 3600


@dataclass
class SendResult:
    ok: bool
    provider_id: str = ""
    error: str = ""


@dataclass
class ProviderStatus:
    linked: bool = False
    number: str | None = None
    templates: list[dict] = field(default_factory=list)
    error: str = ""


class MessagingProvider:
    """No provider: every send reports 'not configured' and the caller queues the message."""

    name = "none"

    @property
    def configured(self) -> bool:
        return False

    def missing(self) -> list[str]:
        return ["MUNSHI_WHATSAPP_PROVIDER"]

    async def send_reminder(self, phone: str, customer: str, amount: str, shop: str, language: str) -> SendResult:
        return SendResult(False, error="WhatsApp is not configured.")

    async def send_invite(self, phone: str, shop: str, code: str, language: str) -> SendResult:
        return SendResult(False, error="WhatsApp is not configured.")

    async def validate(self) -> tuple[bool, str]:
        return False, "No WhatsApp provider configured."

    async def status(self) -> ProviderStatus:
        return ProviderStatus()


class MetaWhatsApp(MessagingProvider):
    name = "meta"
    REQUIRED = ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_REMINDER_TEMPLATE")

    def __init__(self, env=None, session_factory=None):
        self.env = os.environ if env is None else env
        self._session_factory = session_factory or aiohttp.ClientSession
        self._cache: dict[str, tuple[float, object]] = {}

    def missing(self) -> list[str]:
        return [k for k in self.REQUIRED if not self.env.get(k)]

    @property
    def configured(self) -> bool:
        return not self.missing()

    @property
    def _base(self) -> str:
        return f"https://graph.facebook.com/{self.env.get('WHATSAPP_GRAPH_VERSION', 'v25.0')}"

    @property
    def _auth(self) -> dict:
        return {"Authorization": f"Bearer {self.env['WHATSAPP_ACCESS_TOKEN']}"}

    async def _send_template(self, phone: str, template: str, language: str, params: list[str]) -> SendResult:
        if not self.configured:
            return SendResult(False, error="Missing: " + ", ".join(self.missing()))
        if not template:
            return SendResult(False, error="No template name configured for this message.")
        body = {"messaging_product": "whatsapp", "to": phone, "type": "template",
                "template": {"name": template, "language": {"code": self.env.get("WHATSAPP_TEMPLATE_LANGUAGE") or language or "ur"},
                             "components": [{"type": "body", "parameters": [{"type": "text", "text": str(p)[:1000]} for p in params]}]}}
        try:
            async with self._session_factory(timeout=aiohttp.ClientTimeout(total=20)) as session:
                async with session.post(f"{self._base}/{self.env['WHATSAPP_PHONE_NUMBER_ID']}/messages", json=body, headers=self._auth) as resp:
                    data = await resp.json(content_type=None)
                    status = resp.status
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            return SendResult(False, error=f"network: {type(exc).__name__}")
        if status >= 400:
            return SendResult(False, error=scrub_secrets(str(((data or {}).get("error") or {}).get("message", status)))[:300])
        return SendResult(True, provider_id=((data or {}).get("messages") or [{}])[0].get("id", ""))

    async def send_reminder(self, phone, customer, amount, shop, language) -> SendResult:
        return await self._send_template(phone, self.env.get("WHATSAPP_REMINDER_TEMPLATE", ""), language, [customer, amount, shop])

    async def send_invite(self, phone, shop, code, language) -> SendResult:
        return await self._send_template(phone, self.env.get("WHATSAPP_INVITE_TEMPLATE", ""), language, [shop, code])

    async def _get(self, url: str) -> tuple[int, dict]:
        async with self._session_factory(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.get(url, headers=self._auth) as resp:
                return resp.status, (await resp.json(content_type=None)) or {}

    async def validate(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "Missing: " + ", ".join(self.missing())
        try:
            status, data = await self._get(f"{self._base}/{self.env['WHATSAPP_PHONE_NUMBER_ID']}?fields=display_phone_number,verified_name,quality_rating")
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            return False, f"Could not reach Meta: {type(exc).__name__}"
        if status >= 400:
            return False, scrub_secrets(str((data.get("error") or {}).get("message", status)))
        return True, f"Connected: {data.get('display_phone_number')} ({data.get('verified_name')}), quality {data.get('quality_rating')}"

    async def status(self) -> ProviderStatus:
        """What the Connections screen shows. Cached, so opening the screen does not call Meta every time."""
        if not self.configured:
            return ProviderStatus()
        cached = self._cache.get("status")
        if cached and time.time() - cached[0] < STATUS_TTL_S:
            return cached[1]
        ok, message = await self.validate()
        result = ProviderStatus(linked=ok, error="" if ok else message)
        if ok:
            result.number = message.split("Connected: ")[1].split(" (")[0]
            result.templates = await self._templates()
        self._cache["status"] = (time.time(), result)
        return result

    async def _templates(self) -> list[dict]:
        waba = self.env.get("WHATSAPP_BUSINESS_ACCOUNT_ID")
        if not waba:
            return []
        try:
            status, data = await self._get(f"{self._base}/{waba}/message_templates?fields=name,status,language&limit=50")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return []
        if status >= 400:
            return []
        return [{"name": t.get("name", ""), "status": str(t.get("status", "")).replace("_", " ").capitalize(), "language": t.get("language", "")} for t in data.get("data", [])]

    # ---------- Webhooks ----------
    def verify_subscription(self, mode: str, token: str, challenge: str) -> str | None:
        expected = self.env.get("WHATSAPP_VERIFY_TOKEN", "")
        if mode == "subscribe" and expected and hmac.compare_digest((token or "").encode(), expected.encode()):
            return challenge
        return None

    def verify_signature(self, body: bytes, header: str) -> bool:
        secret = self.env.get("WHATSAPP_APP_SECRET", "")
        if not secret or not header.startswith("sha256="):
            return False
        return hmac.compare_digest(hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(), header[7:])

    @staticmethod
    def parse_events(payload: dict) -> list[dict]:
        """Flatten a webhook payload into status updates and inbound messages."""
        events = []
        for entry in payload.get("entry", []) if isinstance(payload, dict) else []:
            for change in entry.get("changes", []):
                value = change.get("value") or {}
                for st in value.get("statuses", []):
                    events.append({"type": "status", "id": st.get("id"), "status": st.get("status"), "error": "; ".join(e.get("title", "") for e in st.get("errors", []))})
                for msg in value.get("messages", []):
                    text = (msg.get("text") or {}).get("body", "") or (msg.get("button") or {}).get("text", "")
                    events.append({"type": "inbound", "from": msg.get("from"), "text": text})
        return events


class TwilioWhatsApp(MessagingProvider):
    name = "twilio"
    REQUIRED = ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM", "TWILIO_REMINDER_CONTENT_SID")

    def __init__(self, env=None, session_factory=None):
        self.env = os.environ if env is None else env
        self._session_factory = session_factory or aiohttp.ClientSession

    def missing(self) -> list[str]:
        return [k for k in self.REQUIRED if not self.env.get(k)]

    @property
    def configured(self) -> bool:
        return not self.missing()

    async def _send(self, phone: str, content_sid: str, variables: dict) -> SendResult:
        if not self.configured:
            return SendResult(False, error="Missing: " + ", ".join(self.missing()))
        if not content_sid:
            return SendResult(False, error="No content template configured for this message.")
        sid = self.env["TWILIO_ACCOUNT_SID"]
        form = {"From": self.env["TWILIO_WHATSAPP_FROM"], "To": f"whatsapp:+{phone.lstrip('+')}", "ContentSid": content_sid, "ContentVariables": json.dumps(variables)}
        try:
            basic = base64.b64encode(f"{sid}:{self.env['TWILIO_AUTH_TOKEN']}".encode()).decode()
            async with self._session_factory(timeout=aiohttp.ClientTimeout(total=20)) as session:
                async with session.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=form, headers={"Authorization": f"Basic {basic}"}) as resp:
                    data = await resp.json(content_type=None)
                    status = resp.status
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            return SendResult(False, error=f"network: {type(exc).__name__}")
        if status >= 400:
            return SendResult(False, error=scrub_secrets(str((data or {}).get("message", status)))[:300])
        return SendResult(True, provider_id=(data or {}).get("sid", ""))

    async def send_reminder(self, phone, customer, amount, shop, language) -> SendResult:
        return await self._send(phone, self.env.get("TWILIO_REMINDER_CONTENT_SID", ""), {"1": customer, "2": amount, "3": shop})

    async def send_invite(self, phone, shop, code, language) -> SendResult:
        return await self._send(phone, self.env.get("TWILIO_INVITE_CONTENT_SID", ""), {"1": shop, "2": code})

    async def validate(self) -> tuple[bool, str]:
        return (True, "Credentials present (send a test reminder to confirm).") if self.configured else (False, "Missing: " + ", ".join(self.missing()))

    async def status(self) -> ProviderStatus:
        return ProviderStatus(linked=self.configured, number=self.env.get("TWILIO_WHATSAPP_FROM", "").replace("whatsapp:", "") or None)


def build_provider(env=None, session_factory=None) -> MessagingProvider:
    env = os.environ if env is None else env
    choice = (env.get("MUNSHI_WHATSAPP_PROVIDER") or "none").lower()
    if choice == "meta":
        return MetaWhatsApp(env, session_factory)
    if choice == "twilio":
        return TwilioWhatsApp(env, session_factory)
    return MessagingProvider()


def normalise_phone(phone: str | None) -> str | None:
    """Pakistani numbers to E.164 digits without the plus (923001234567). None when it cannot be a mobile number."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("0092"):
        digits = digits[2:]
    if digits.startswith("03") and len(digits) == 11:
        digits = "92" + digits[1:]
    elif digits.startswith("3") and len(digits) == 10:
        digits = "92" + digits
    return digits if digits.startswith("923") and len(digits) == 12 else None


def phone_ref(phone: str) -> str:
    return hashlib.sha256(phone.encode()).hexdigest()[:12]

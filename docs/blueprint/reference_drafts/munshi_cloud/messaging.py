"""WhatsApp reminders behind a provider abstraction.

  MUNSHI_WHATSAPP_PROVIDER = meta (WhatsApp Cloud API, direct) | twilio | none (default: messages are queued, never sent)

Meta Cloud API (needs a Meta Business account, a WhatsApp Business phone number and an approved template):
  WHATSAPP_ACCESS_TOKEN        permanent System User token with whatsapp_business_messaging permission
  WHATSAPP_PHONE_NUMBER_ID     the sending number's id (WhatsApp Manager > API setup)
  WHATSAPP_APP_SECRET          verifies X-Hub-Signature-256 on webhooks
  WHATSAPP_VERIFY_TOKEN        any long random string; entered again in the webhook settings
  WHATSAPP_GRAPH_VERSION       default v25.0; check Meta's changelog, since versions are retired about two years after release
  WHATSAPP_REMINDER_TEMPLATE   approved template name, body variables {{1}} customer, {{2}} amount, {{3}} shop
  WHATSAPP_TEMPLATE_LANGUAGE   template language code as approved, e.g. ur or en

Twilio (alternative BSP): TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_FROM (whatsapp:+92...),
  TWILIO_REMINDER_CONTENT_SID (approved Content template).

Business-initiated messages outside the 24-hour customer window must use an approved template. That is why
reminders go out as templates, never as free text. Replies of STOP/BAND/روکیں opt the number out.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
from dataclasses import dataclass

import aiohttp

log = logging.getLogger("munshi.messaging")

STOP_WORDS = re.compile(r"^\s*(stop|unsubscribe|band|bas|mat bhejo|روکیں|بند|بس)\s*$", re.IGNORECASE)


@dataclass
class SendResult:
    ok: bool
    provider_id: str = ""
    error: str = ""


class MessagingProvider:
    name = "none"

    @property
    def configured(self) -> bool:
        return False

    def missing(self) -> list[str]:
        return ["MUNSHI_WHATSAPP_PROVIDER"]

    async def send_reminder(self, phone: str, customer: str, amount: str, shop: str, language: str) -> SendResult:
        return SendResult(False, error="WhatsApp is not configured.")

    async def validate(self) -> tuple[bool, str]:
        return False, "No WhatsApp provider configured."


class MetaWhatsApp(MessagingProvider):
    name = "meta"
    REQUIRED = ("WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_REMINDER_TEMPLATE")

    def __init__(self, env=None, session_factory=None):
        self.env = os.environ if env is None else env
        self._session_factory = session_factory or aiohttp.ClientSession

    def missing(self) -> list[str]:
        return [k for k in self.REQUIRED if not self.env.get(k)]

    @property
    def configured(self) -> bool:
        return not self.missing()

    @property
    def _base(self) -> str:
        return f"https://graph.facebook.com/{self.env.get('WHATSAPP_GRAPH_VERSION', 'v25.0')}"

    async def send_reminder(self, phone, customer, amount, shop, language) -> SendResult:
        if not self.configured:
            return SendResult(False, error="Missing: " + ", ".join(self.missing()))
        body = {
            "messaging_product": "whatsapp", "to": phone, "type": "template",
            "template": {"name": self.env["WHATSAPP_REMINDER_TEMPLATE"], "language": {"code": self.env.get("WHATSAPP_TEMPLATE_LANGUAGE", language or "ur")},
                         "components": [{"type": "body", "parameters": [{"type": "text", "text": v} for v in (customer, amount, shop)]}]},
        }
        url = f"{self._base}/{self.env['WHATSAPP_PHONE_NUMBER_ID']}/messages"
        try:
            async with self._session_factory(timeout=aiohttp.ClientTimeout(total=20)) as s:
                async with s.post(url, json=body, headers={"Authorization": f"Bearer {self.env['WHATSAPP_ACCESS_TOKEN']}"}) as resp:
                    data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as exc:
            return SendResult(False, error=f"network: {exc}")
        if resp.status >= 400:
            return SendResult(False, error=str((data or {}).get("error", {}).get("message", resp.status))[:300])
        return SendResult(True, provider_id=(data.get("messages") or [{}])[0].get("id", ""))

    async def validate(self) -> tuple[bool, str]:
        if not self.configured:
            return False, "Missing: " + ", ".join(self.missing())
        url = f"{self._base}/{self.env['WHATSAPP_PHONE_NUMBER_ID']}?fields=display_phone_number,verified_name,quality_rating"
        try:
            async with self._session_factory(timeout=aiohttp.ClientTimeout(total=15)) as s:
                async with s.get(url, headers={"Authorization": f"Bearer {self.env['WHATSAPP_ACCESS_TOKEN']}"}) as resp:
                    data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as exc:
            return False, f"Could not reach Meta: {exc}"
        if resp.status >= 400:
            return False, str((data or {}).get("error", {}).get("message", resp.status))
        return True, f"Connected: {data.get('display_phone_number')} ({data.get('verified_name')}), quality {data.get('quality_rating')}"

    # ---------- Webhooks ----------
    def verify_subscription(self, mode: str, token: str, challenge: str) -> str | None:
        expected = self.env.get("WHATSAPP_VERIFY_TOKEN", "")
        if mode == "subscribe" and expected and hmac.compare_digest(token or "", expected):
            return challenge
        return None

    def verify_signature(self, body: bytes, header: str) -> bool:
        secret = self.env.get("WHATSAPP_APP_SECRET", "")
        if not secret or not header.startswith("sha256="):
            return False
        digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(digest, header[7:])

    @staticmethod
    def parse_events(payload: dict) -> list[dict]:
        """Flatten a webhook payload into status updates and inbound messages."""
        events = []
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                for st in value.get("statuses", []):
                    events.append({"type": "status", "id": st.get("id"), "status": st.get("status"),
                                   "error": "; ".join(e.get("title", "") for e in st.get("errors", []))})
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

    async def send_reminder(self, phone, customer, amount, shop, language) -> SendResult:
        if not self.configured:
            return SendResult(False, error="Missing: " + ", ".join(self.missing()))
        sid = self.env["TWILIO_ACCOUNT_SID"]
        form = {"From": self.env["TWILIO_WHATSAPP_FROM"], "To": f"whatsapp:+{phone.lstrip('+')}", "ContentSid": self.env["TWILIO_REMINDER_CONTENT_SID"],
                "ContentVariables": json.dumps({"1": customer, "2": amount, "3": shop})}
        try:
            async with self._session_factory(timeout=aiohttp.ClientTimeout(total=20), auth=aiohttp.BasicAuth(sid, self.env["TWILIO_AUTH_TOKEN"])) as s:
                async with s.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=form) as resp:
                    data = await resp.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError) as exc:
            return SendResult(False, error=f"network: {exc}")
        if resp.status >= 400:
            return SendResult(False, error=str(data.get("message", resp.status))[:300])
        return SendResult(True, provider_id=data.get("sid", ""))

    async def validate(self) -> tuple[bool, str]:
        return (True, "Credentials present (send a test reminder to confirm).") if self.configured else (False, "Missing: " + ", ".join(self.missing()))


def build_provider(env=None) -> MessagingProvider:
    env = os.environ if env is None else env
    choice = env.get("MUNSHI_WHATSAPP_PROVIDER", "none").lower()
    if choice == "meta":
        return MetaWhatsApp(env)
    if choice == "twilio":
        return TwilioWhatsApp(env)
    return MessagingProvider()


def normalise_phone(phone: str | None) -> str | None:
    """Pakistani numbers to E.164 digits (923001234567). Returns None when it cannot be a mobile number."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("0092"):
        digits = digits[2:]
    if digits.startswith("03") and len(digits) == 11:
        digits = "92" + digits[1:]
    if digits.startswith("3") and len(digits) == 10:
        digits = "92" + digits
    return digits if 11 <= len(digits) <= 15 else None


def phone_ref(phone: str) -> str:
    return hashlib.sha256(phone.encode()).hexdigest()[:12]

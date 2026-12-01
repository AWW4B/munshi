"""Messages through the shop's own WhatsApp Business account (Meta's Cloud API).

The shop computer talks to Meta directly; nothing goes through our online service. Meta only lets a business start a
conversation with a message template it has approved, so the shop creates the templates below once in its account.
A message is written down before it is sent, so a failure can be retried without making anything twice.
"""
import base64
import json
import os
import re
import urllib.error
import urllib.request

from fastapi import HTTPException

from ..db import atomic, get_setting, set_setting, shop_now

URL = os.environ.get("POS_WHATSAPP_URL", "https://graph.facebook.com").rstrip("/")

# kind -> (what it is, the template's suggested name, its body text, who may send it)
KINDS = {
    "receipt": ("Receipt", "shop_receipt", "Dear {{1}}, thank you for shopping at {{2}}. Receipt {{3}}: total {{4}}, paid {{5}}.", "any"),
    "reminder": ("Payment reminder", "shop_reminder", "Dear {{1}}, this is a reminder from {{2}}: your balance is {{3}}.", "staff"),
    "statement": ("Statement", "shop_statement", "Dear {{1}}, your account at {{2}}: balance {{3}}. Latest entries: {{4}}.", "staff"),
    "order": ("Order to supplier", "shop_order", "Dear {{1}}, {{2}} would like to order {{3}}: {{4}}. Please confirm.", "staff"),
}


# ---------------------------------------------------------------- the secret
def _windows(function: str, data: bytes) -> bytes:
    """Windows data protection: only this Windows user on this computer can read the result back."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    source, result = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    if not getattr(ctypes.windll.crypt32, function)(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
        raise OSError("Windows could not protect the token.")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(result.data)


def seal(token: str) -> str:
    if os.name != "nt":
        raise HTTPException(400, "The WhatsApp token can only be stored on a Windows shop computer.")
    return base64.b64encode(_windows("CryptProtectData", token.encode())).decode()


def open_sealed(value: str) -> str:
    try:
        return _windows("CryptUnprotectData", base64.b64decode(value)).decode()
    except (OSError, ValueError):
        return ""  # restored on another computer: it has to be entered again


# ---------------------------------------------------------------- setup
def config(conn, business: int) -> dict:
    try:
        saved = json.loads(get_setting(conn, f"tenant:{business}:whatsapp", "") or "{}")
    except ValueError:
        saved = {}
    return {"phone_number_id": "", "api_version": "v23.0", "language": "en", "country_code": "92",
            **saved, "templates": {**{k: v[1] for k, v in KINDS.items()}, **saved.get("templates", {})}}


def _token_key(business: int) -> str:
    return f"tenant:{business}:whatsapp_token"  # "token" keeps it out of settings replies and audit details


def token(conn, business: int) -> str:
    return open_sealed(get_setting(conn, _token_key(business), "") or "")


def ready(conn, business: int) -> bool:
    return bool(config(conn, business)["phone_number_id"] and token(conn, business))


@atomic
def save_config(conn, business: int, payload: dict) -> None:
    values = config(conn, business)
    checks = {"phone_number_id": r"\d{5,25}|", "api_version": r"v\d{1,2}\.\d", "language": r"[a-z]{2}(_[A-Z]{2})?",
              "country_code": r"\d{1,4}"}
    for key, pattern in checks.items():
        if key in payload:
            value = str(payload[key]).strip()
            if not re.fullmatch(pattern, value):
                raise HTTPException(400, f"Check the {key.replace('_', ' ')}.")
            values[key] = value
    for kind, name in (payload.get("templates") or {}).items():
        if kind not in KINDS or not re.fullmatch(r"[a-z0-9_]{1,128}", str(name)):
            raise HTTPException(400, "A template name uses small letters, digits and underscores.")
        values["templates"][kind] = name
    set_setting(conn, f"tenant:{business}:whatsapp", json.dumps(values))
    if payload.get("token"):
        secret = str(payload["token"]).strip()
        if not 20 <= len(secret) <= 1000 or any(c.isspace() for c in secret):
            raise HTTPException(400, "That does not look like an access token.")
        set_setting(conn, _token_key(business), seal(secret))
    if payload.get("disconnect"):
        set_setting(conn, _token_key(business), "")


def number(raw: str, country: str) -> str:
    """The number as WhatsApp wants it: country code and digits, no plus."""
    text = str(raw or "").strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = country + digits[1:]
    elif not text.startswith("+") and not digits.startswith(country):
        digits = country + digits
    if not 10 <= len(digits) <= 15:
        raise HTTPException(400, "Enter a full WhatsApp number, for example 0300 1234567.")
    return digits


# ---------------------------------------------------------------- sending
def deliver(conn, business: int, message_id: int) -> dict:
    """Try to send one stored message and record exactly what happened."""
    row = conn.execute("SELECT * FROM wa_messages WHERE id=? AND business_id=?", (message_id, business)).fetchone()
    settings = config(conn, business)
    body = {"messaging_product": "whatsapp", "to": row["to_number"], "type": "template", "template": {
        "name": row["template"], "language": {"code": settings["language"]},
        "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in json.loads(row["params"])]}]}}
    request = urllib.request.Request(
        f"{URL}/{settings['api_version']}/{settings['phone_number_id']}/messages", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token(conn, business)}"})
    status, provider, error = "failed", "", ""
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            provider = (json.loads(response.read()).get("messages") or [{}])[0].get("id", "")
        status = "sent" if provider else "unsure"
        error = "" if provider else "WhatsApp answered without a message number."
    except urllib.error.HTTPError as exc:
        try:
            error = str(json.loads(exc.read())["error"]["message"])[:300]
        except (ValueError, KeyError, TypeError):
            error = f"WhatsApp refused the message ({exc.code})."
        status = "unsure" if exc.code >= 500 else "failed"
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            status, error = "unsure", "No answer in time. It may or may not have been sent."
        else:
            status, error = "pending", "WhatsApp could not be reached. Check the internet, then press Retry."
    except (TimeoutError, OSError, ValueError):
        status, error = "unsure", "The connection broke. It may or may not have been sent."
    conn.execute("UPDATE wa_messages SET status=?, provider_id=?, error=?, attempts=attempts+1, sent_at=? WHERE id=?",
                 (status, provider, error, shop_now() if status == "sent" else None, message_id))
    return dict(conn.execute("SELECT id, kind, to_number, status, error, attempts, sent_at FROM wa_messages WHERE id=?",
                             (message_id,)).fetchone())

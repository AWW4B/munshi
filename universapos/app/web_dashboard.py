"""The Owner's figures on the web, read only, without the online service being able to read them.

The shop computer makes a secret key and shows it as a link: https://…/owner#<shop id>.<key>. A browser never sends
the part after # to any server, so only the Owner's browser and this computer hold the key. Requests and answers are
AES-256-GCM encrypted with it; the service in between forwards bytes it cannot open and stores none of them.
Turning the dashboard off, or making a new link, makes every older link useless.
"""
import base64
import json
import os
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import cloud
from .db import connect, get_setting, set_setting
from .services import dashboard

ASKED, ANSWERED = b"upos-owner-v1:ask", b"upos-owner-v1:answer"  # an answer cannot be passed off as a request
FRESH_SECONDS = 300
_SUFFIX = ":web_dashboard_token"  # "token" keeps the key out of settings responses and audit details


def _setting(business_id: int) -> str:
    return f"tenant:{business_id}{_SUFFIX}"


def enabled_businesses(conn) -> list:
    rows = conn.execute("SELECT key FROM settings WHERE key LIKE ? AND value<>''", (f"tenant:%{_SUFFIX}",)).fetchall()
    return [int(r["key"].split(":")[1]) for r in rows]


def link(conn, business_id: int) -> str:
    """The Owner's link, or "" while the dashboard is off or the computer has never been online."""
    key = get_setting(conn, _setting(business_id), "")
    shop = get_setting(conn, f"tenant:{business_id}:cloud_shop_id", "")
    return f"{cloud.URL.removesuffix('/cloud')}/owner#{shop}.{key}" if key and shop else ""


def turn_on(conn, business_id: int) -> None:
    """A new key every time. The caller has registered the computer online."""
    set_setting(conn, _setting(business_id), base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("="))


def turn_off(conn, business_id: int) -> None:
    set_setting(conn, _setting(business_id), "")


def _figures(conn, business: int) -> dict | None:
    owner = conn.execute(
        "SELECT u.* FROM users u JOIN roles r ON r.id=u.role_id WHERE u.business_id=? AND u.is_active=1 "
        "AND r.name IN ('business_owner','owner') ORDER BY r.name, u.id LIMIT 1", (business,)).fetchone()
    if not owner:
        return None
    cards = dashboard.cards(conn, dict(owner), business)
    cards.pop("recent_sales")
    cards["low_stock"] = [{"name": p["name"], "qty": p["stock_qty"]} for p in cards["low_stock"]]
    cards["shop"] = get_setting(conn, f"tenant:{business}:shop_name", "") or "Shop"
    return cards


def answer(raw: bytes) -> bytes | None:
    """The encrypted reply to an encrypted request; None for anything not made with a current key."""
    if not 28 < len(raw) <= 4096:
        return None
    conn = connect()
    try:
        for business in enabled_businesses(conn):
            key = get_setting(conn, _setting(business), "")
            cipher = AESGCM(base64.urlsafe_b64decode(key + "=" * (-len(key) % 4)))
            try:
                asked = json.loads(cipher.decrypt(raw[:12], raw[12:], ASKED))
            except (InvalidTag, ValueError):
                continue
            if abs(time.time() - float(asked.get("at") or 0)) > FRESH_SECONDS:
                reply = {"error": "This device's clock is wrong, or the request is old."}
            else:
                reply = _figures(conn, business) or {"error": "This shop has no active owner."}
            reply["id"] = asked.get("id")
            nonce = os.urandom(12)
            return nonce + cipher.encrypt(nonce, json.dumps(reply, ensure_ascii=False, default=str).encode(), ANSWERED)
        return None
    finally:
        conn.close()

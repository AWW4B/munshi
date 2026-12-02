"""The Owner's figures on the web, read only, without the online service being able to read them.

The key is made from the Business Owner's own username and password (PBKDF2), on this computer when the dashboard is
turned on and in the browser when the Owner signs in on the website. So the Owner signs in with the same username and
password as in the app, and the key itself never travels. Requests and answers are AES-256-GCM encrypted with it; the
service in between forwards bytes it cannot open and stores none of them. Turning the dashboard off, or changing the
password, makes the old key useless.
"""
import base64
import hashlib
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


def derive_key(username: str, password: str) -> str:
    """The same 43 characters the website works out in the browser from the same username and password."""
    raw = hashlib.pbkdf2_hmac("sha256", password.encode(), b"upos-owner-web:" + username.strip().lower().encode(), 200_000, 32)
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def whose(conn, business_id: int) -> str:
    """The username that signs in on the website, or "" while the dashboard is off."""
    return get_setting(conn, _setting(business_id), "") and get_setting(conn, f"tenant:{business_id}:web_dashboard_user", "")


def turn_on(conn, business_id: int, username: str, password: str) -> None:
    """The caller has checked the password and registered the computer online."""
    set_setting(conn, _setting(business_id), derive_key(username, password))
    set_setting(conn, f"tenant:{business_id}:web_dashboard_user", username)


def rekey(conn, business_id: int, username: str, password: str) -> None:
    """The person whose password opens the dashboard changed it: the key follows."""
    if get_setting(conn, _setting(business_id), "") and get_setting(conn, f"tenant:{business_id}:web_dashboard_user", "").lower() == username.lower():
        turn_on(conn, business_id, username, password)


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

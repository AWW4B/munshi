"""The Shop PC's link to the online service. Only the shop name (once) and activity
metadata go out from here; questions to the assistant pass through its proxy.
Everything here is optional: with no internet the shop keeps working.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request

from .db import DATA_DIR, connect, get_setting, set_setting

URL = os.environ.get("POS_CLOUD", "https://universalpos.duckdns.org/cloud").rstrip("/")
OUTBOX = DATA_DIR / "outbox.jsonl"
_lock = threading.Lock()


class Offline(Exception):
    """The service could not be reached."""


class Refused(Exception):
    """The service answered with an error."""


def proxy_url() -> str:
    return f"{URL}/v1/openai/v1"


def _key(business_id: int) -> str:
    # "token" in the name keeps it out of settings responses and audit details.
    return f"tenant:{business_id}:cloud_agent_token"


def token(conn, business_id: int) -> str:
    return (get_setting(conn, _key(business_id), "") or "").strip()


def _call(path: str, key: str = "", body=None):
    request = urllib.request.Request(
        URL + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {key}"} if key else {})})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail")
        except (ValueError, AttributeError):
            detail = None
        raise Refused(detail or "The online service refused the request.") from exc
    except (OSError, ValueError) as exc:
        raise Offline() from exc


def shop_id(business_id: int) -> str:
    """This shop's online id (not a secret); empty until it has registered."""
    from .db import connect
    conn = connect()
    try:
        return get_setting(conn, f"tenant:{business_id}:cloud_shop_id", "") or ""
    finally:
        conn.close()


def any_token(conn) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key LIKE 'tenant:%:cloud_agent_token'").fetchone()
    return row["value"] if row else ""


def ensure_registered(conn, business_id: int) -> str:
    """Register this computer once, and learn its online id."""
    key = token(conn, business_id)
    if not key:
        shop = conn.execute("SELECT name FROM businesses WHERE id=?", (business_id,)).fetchone()
        reply = _call("/v1/shops/register", body={"shop_name": shop["name"]})
        key = reply["token"]
        set_setting(conn, _key(business_id), key)
        set_setting(conn, f"tenant:{business_id}:cloud_shop_id", reply["shop_id"])
        conn.commit()
    elif not get_setting(conn, f"tenant:{business_id}:cloud_shop_id", ""):
        set_setting(conn, f"tenant:{business_id}:cloud_shop_id", _call("/v1/agent/access", key)["shop_id"])
        conn.commit()
    return key


def access(conn, business_id: int) -> dict:
    """{"online": bool, "state": not_requested|pending|approved|denied|revoked|None}"""
    key = token(conn, business_id)
    if not key:
        try:
            _call("/health")  # without internet, asking for access cannot work: say so
        except Offline:
            return {"online": False, "state": None}
        except Refused:
            pass
        return {"online": True, "state": "not_requested"}
    try:
        state = _call("/v1/agent/access", key)["state"]
    except Offline:
        return {"online": False, "state": None}
    return {"online": True, "state": state}


def request_access(conn, business_id: int) -> dict:
    key = ensure_registered(conn, business_id)
    return {"online": True, "state": _call("/v1/agent/access/request", key, body={})["state"]}


def record(event: str, ok: bool) -> None:
    """Queue activity metadata; it is sent when the service is reachable."""
    line = json.dumps({"event": event, "ok": ok, "at": time.time()})
    with _lock:
        if OUTBOX.is_file() and OUTBOX.stat().st_size > 1_000_000:
            return  # a computer offline for months must not fill its disk
        with open(OUTBOX, "a", encoding="utf-8") as out:
            out.write(line + "\n")


def flush() -> int:
    """Send queued events. They stay queued unless the service confirms them."""
    with _lock:
        if not OUTBOX.is_file():
            return 0
        lines = OUTBOX.read_text(encoding="utf-8").splitlines()
    if not lines:
        return 0
    conn = connect()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key LIKE 'tenant:%:cloud_agent_token'").fetchone()
    finally:
        conn.close()
    if not row:
        return 0
    batch = lines[:200]
    try:
        _call("/v1/events", row["value"], body={"events": [json.loads(line) for line in batch]})
    except (Offline, Refused):
        return 0
    with _lock:
        rest = OUTBOX.read_text(encoding="utf-8").splitlines()[len(batch):]
        temporary = OUTBOX.with_suffix(".tmp")
        temporary.write_text("".join(line + "\n" for line in rest), encoding="utf-8")
        os.replace(temporary, OUTBOX)
    return len(batch)


def start_sender(seconds: int = 60) -> None:
    def loop():
        while True:
            time.sleep(seconds)
            try:
                flush()
            except Exception:  # noqa: BLE001 - never let sending logs affect the shop
                pass

    threading.Thread(target=loop, daemon=True).start()

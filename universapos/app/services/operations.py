"""Transactional request helpers local to the POS service layer.

The idempotency table is deliberately created here rather than in db.py. It is
additive and independent of the core schema, so existing installations need no
core migration to safely retry checkout, payment, return and purchase requests.
"""
from contextlib import contextmanager
import hashlib
import itertools
import json

from fastapi import HTTPException

from ..db import shop_now

_savepoint_ids = itertools.count(1)


@contextmanager
def savepoint(conn):
    """A nest-safe SAVEPOINT that always releases after a rollback.

    SQLite connections use autocommit; SAVEPOINT starts the transaction and
    releasing the outermost savepoint commits it. Audits and idempotency
    responses must therefore be written before leaving this context.
    """
    name = f"pos_tx_{next(_savepoint_ids)}"
    conn.execute(f"SAVEPOINT {name}")
    try:
        yield
        conn.execute(f"RELEASE {name}")
    except Exception:
        try:
            conn.execute(f"ROLLBACK TO {name}")
        finally:
            conn.execute(f"RELEASE {name}")
        raise


def request_key(payload, header_key=""):
    value = header_key or (payload or {}).get("idempotency_key") or ""
    if not isinstance(value, str):
        raise HTTPException(400, "Idempotency-Key must be text.")
    value = value.strip()
    if len(value) > 255:
        raise HTTPException(400, "Idempotency-Key must be at most 255 characters.")
    return value


def _payload_hash(payload):
    body = dict(payload or {})
    body.pop("idempotency_key", None)
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"),
                         default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _ensure_table(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS app_idempotency ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "business_id INTEGER NOT NULL, user_id INTEGER NOT NULL, "
        "operation VARCHAR(64) NOT NULL, idem_key VARCHAR(255) NOT NULL, "
        "request_hash VARCHAR(64) NOT NULL, response_json TEXT, "
        "created_at TEXT, "
        "UNIQUE(business_id, user_id, operation, idem_key))")


def begin_idempotent(conn, business_id, user_id, operation, key, payload):
    """Reserve a key, or return the stored response for an exact retry."""
    if not key:
        return None
    _ensure_table(conn)
    request_hash = _payload_hash(payload)
    cur = conn.execute(
        "INSERT OR IGNORE INTO app_idempotency(business_id,user_id,operation,"
        "idem_key,request_hash,response_json,created_at) VALUES(?,?,?,?,?,NULL,?)",
        (business_id, user_id, operation, key, request_hash, shop_now()))
    if cur.rowcount:
        return None
    row = conn.execute(
        "SELECT request_hash,response_json FROM app_idempotency "
        "WHERE business_id=? AND user_id=? AND operation=? AND idem_key=?",
        (business_id, user_id, operation, key)).fetchone()
    if not row or row["request_hash"] != request_hash:
        raise HTTPException(409, "This idempotency key was used for a different request.")
    if row["response_json"] is None:
        raise HTTPException(409, "A request with this idempotency key is still running.")
    return json.loads(row["response_json"])


def finish_idempotent(conn, business_id, user_id, operation, key, response):
    if not key:
        return
    conn.execute(
        "UPDATE app_idempotency SET response_json=? WHERE business_id=? "
        "AND user_id=? AND operation=? AND idem_key=?",
        (json.dumps(response, separators=(",", ":"), default=str),
         business_id, user_id, operation, key))

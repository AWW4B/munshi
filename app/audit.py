"""Tenant-scoped audit helpers with recursive secret redaction."""
import json
import re

from .db import column_exists, shop_now

_SENSITIVE = re.compile(
    r"(password|passwd|token|secret|api[_-]?key|authorization|cookie|openai)",
    re.I,
)


def _redact(value, key=""):
    if _SENSITIVE.search(str(key)):
        return "***"
    if isinstance(value, dict):
        return {k: _redact(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact(v, key) for v in value]
    return value


def log(conn, user_id, action, entity, entity_id=None, details=None,
        business_id=None):
    if business_id is None and user_id is not None:
        row = conn.execute(
            "SELECT business_id FROM users WHERE id=?", (user_id,)).fetchone()
        business_id = (row["business_id"] if row else 1) or 1
    safe_details = json.dumps(_redact(details or {}), default=str)
    # Keep compatibility with an old backup while migration 8 is pending.
    if column_exists(conn, "audit_log", "business_id"):
        conn.execute(
            "INSERT INTO audit_log(user_id, business_id, action, entity, entity_id, "
            "details, created_at) VALUES(?,?,?,?,?,?,?)",
            (user_id, business_id or 1, action, entity, entity_id,
             safe_details, shop_now()),
        )
    else:
        conn.execute(
            "INSERT INTO audit_log(user_id, action, entity, entity_id, details, "
            "created_at) VALUES(?,?,?,?,?,?)",
            (user_id, action, entity, entity_id, safe_details, shop_now()),
        )


def log_schema_change(conn, user_id, action, entity, entity_id, before, after,
                      business_id=None):
    """Schema changes record both the before and after structure."""
    log(conn, user_id, action, entity, entity_id,
        {"before": before, "after": after}, business_id=business_id)


def log_record_change(conn, user_id, action, entity, entity_id, old, new,
                      business_id=None):
    log(conn, user_id, action, entity, entity_id, {"old": old, "new": new},
        business_id=business_id)

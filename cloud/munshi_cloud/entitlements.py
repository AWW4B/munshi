"""What a shop (or one of its devices) is allowed to do, and the limits it runs under (product plan M3.1, 04 section 2.2).

Billing does not exist yet, and every current shop keeps full access: the default plan enables everything. Operators restrict a
tenant, a shop or a single device with *overrides* (a feature turned off, or a limit changed), each with a reason, an author and an
optional end time, and every change is written to the audit log. When billing arrives it only has to set a tenant's plan or add
overrides; no code that checks a feature changes.

Resolution order, most specific wins: tenant -> shop -> device. At the same level a deny beats an allow. Expired overrides and
revoked overrides are ignored. A suspended tenant is stopped earlier, at login.
"""

from __future__ import annotations

import time
import uuid
from functools import wraps

from aiohttp import web

FEATURES = ("ask", "voice", "whatsapp", "reports", "entries", "import", "custom_tables", "byo_db", "trusted_grant", "desktop", "mobile")
DEFAULT_LIMITS = {"max_mobile_devices": 5, "monthly_questions": None}      # None = the tenant's own quota decides
PLANS = {"pilot": {"features": {f: True for f in FEATURES}, "limits": dict(DEFAULT_LIMITS)}}

SCHEMA = """
CREATE TABLE IF NOT EXISTS entitlement_overrides (
    id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, shop_id TEXT, device_id TEXT, feature TEXT NOT NULL,
    effect TEXT NOT NULL CHECK (effect IN ('allow','deny')), limit_value INTEGER, reason TEXT NOT NULL, set_by TEXT NOT NULL,
    starts_at REAL NOT NULL, ends_at REAL, created_at REAL NOT NULL, revoked_at REAL);
CREATE INDEX IF NOT EXISTS entitlement_overrides_tenant ON entitlement_overrides(tenant_id, revoked_at);
"""


class EntitlementError(ValueError):
    pass


def install(store) -> None:
    store.extend(SCHEMA)


def _level(row: dict) -> int:
    return 2 if row["device_id"] else 1 if row["shop_id"] else 0


def resolve(store, tenant_id: str, shop_id: str | None = None, device_id: str | None = None, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    tenant = store.get_tenant(tenant_id) or {}
    plan = PLANS.get(tenant.get("plan", "pilot"), PLANS["pilot"])
    features, limits, reasons = dict(plan["features"]), dict(plan["limits"]), {}
    rows = store._all(
        "SELECT * FROM entitlement_overrides WHERE tenant_id = ? AND revoked_at IS NULL AND starts_at <= ? AND (ends_at IS NULL OR ends_at > ?)", (tenant_id, now, now))
    rows = [r for r in rows if (not r["shop_id"] or r["shop_id"] == shop_id) and (not r["device_id"] or r["device_id"] == device_id)]
    for level in (0, 1, 2):
        at_level = [r for r in rows if _level(r) == level]
        for feature in {r["feature"] for r in at_level}:
            same = [r for r in at_level if r["feature"] == feature]
            winner = next((r for r in same if r["effect"] == "deny"), same[0])
            if feature.startswith("limit:"):
                limits[feature[6:]] = winner["limit_value"]
            else:
                features[feature] = winner["effect"] == "allow"
                reasons[feature] = winner["reason"] if winner["effect"] == "deny" else None
    return {"features": features, "limits": limits, "reasons": {k: v for k, v in reasons.items() if v}}


def allowed(store, feature: str, tenant_id: str, shop_id: str | None = None, device_id: str | None = None) -> bool:
    return bool(resolve(store, tenant_id, shop_id, device_id)["features"].get(feature, False))


def limit(store, name: str, tenant_id: str, shop_id: str | None = None, device_id: str | None = None):
    return resolve(store, tenant_id, shop_id, device_id)["limits"].get(name)


def set_override(store, *, tenant_id: str, feature: str, effect: str, reason: str, set_by: str, shop_id: str | None = None, device_id: str | None = None,
                 limit_value: int | None = None, ends_at: float | None = None) -> dict:
    name = feature[6:] if feature.startswith("limit:") else feature
    if feature.startswith("limit:"):
        if name not in DEFAULT_LIMITS or not isinstance(limit_value, int) or isinstance(limit_value, bool) or limit_value < 0 or effect != "allow":
            raise EntitlementError("A limit override needs a known limit name, a whole number of 0 or more, and effect 'allow'.")
    elif feature not in FEATURES:
        raise EntitlementError(f"Unknown feature '{feature}'.")
    if effect not in ("allow", "deny"):
        raise EntitlementError("effect must be allow or deny.")
    if len((reason or "").strip()) < 5:
        raise EntitlementError("Say why (at least 5 characters). The reason is recorded.")
    if ends_at is not None and ends_at <= time.time():
        raise EntitlementError("The end time must be in the future.")
    if device_id and not shop_id:
        shop_id = (store._one("SELECT shop_id FROM devices WHERE id = ? AND tenant_id = ?", (device_id, tenant_id)) or {}).get("shop_id")
        if not shop_id:
            raise EntitlementError("That device does not belong to this tenant.")
    if shop_id and not store._one("SELECT 1 AS x FROM shops WHERE id = ? AND tenant_id = ?", (shop_id, tenant_id)):
        raise EntitlementError("That shop does not belong to this tenant.")
    row = {"id": "ent_" + uuid.uuid4().hex[:16], "tenant_id": tenant_id, "shop_id": shop_id, "device_id": device_id, "feature": feature, "effect": effect,
           "limit_value": limit_value, "reason": reason.strip()[:300], "set_by": set_by, "starts_at": time.time(), "ends_at": ends_at, "created_at": time.time(), "revoked_at": None}
    with store._tx() as c:
        c.execute("INSERT INTO entitlement_overrides (id, tenant_id, shop_id, device_id, feature, effect, limit_value, reason, set_by, starts_at, ends_at, created_at, revoked_at) "
                  "VALUES (:id,:tenant_id,:shop_id,:device_id,:feature,:effect,:limit_value,:reason,:set_by,:starts_at,:ends_at,:created_at,:revoked_at)", row)
    store.audit("entitlement.set", {k: row[k] for k in ("id", "feature", "effect", "shop_id", "device_id", "limit_value", "reason", "ends_at")}, actor_id=set_by, tenant_id=tenant_id)
    return row


def clear_override(store, override_id: str, tenant_id: str, by: str) -> bool:
    with store._tx() as c:
        done = c.execute("UPDATE entitlement_overrides SET revoked_at = ? WHERE id = ? AND tenant_id = ? AND revoked_at IS NULL", (time.time(), override_id, tenant_id)).rowcount
    if done:
        store.audit("entitlement.clear", {"id": override_id}, actor_id=by, tenant_id=tenant_id)
    return bool(done)


def list_overrides(store, tenant_id: str) -> list[dict]:
    return store._all("SELECT * FROM entitlement_overrides WHERE tenant_id = ? AND revoked_at IS NULL ORDER BY created_at DESC", (tenant_id,))


def deny_response(feature: str, reasons: dict | None = None) -> web.Response:
    why = (reasons or {}).get(feature)
    message = f"{feature.replace('_', ' ').capitalize()} is turned off for this shop. Please contact Munshi support."
    return web.json_response({"error": message, "code": "feature_disabled", "feature": feature, **({"reason": why} if why else {})}, status=403)


def requires_feature(feature: str):
    """For handlers wrapped by @requires/@endpoint (request already holds the user). Checked on the server on every call."""
    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: web.Request):
            from .api import STORE, USER

            user = request[USER]
            if user.get("tenant_id"):
                resolved = resolve(request.app[STORE], user["tenant_id"])
                if not resolved["features"].get(feature, False):
                    return deny_response(feature, resolved["reasons"])
            return await handler(request)
        for attr in ("required_roles",):
            if hasattr(handler, attr):
                setattr(wrapper, attr, getattr(handler, attr))
        return wrapper
    return decorator

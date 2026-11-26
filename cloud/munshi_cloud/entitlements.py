"""What a shop (or one of its devices) is allowed to do, and the limits it runs under (product plan M3.1, 04 section 2.2).

Billing does not exist yet, so the default plan enables everything except the AI assistant (ask, voice), which an admin switches on per tenant
(accessapi.py). Operators restrict a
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
# The assistant (typing and voice) costs Munshi real money per question, so it is a paid feature: OFF for every tenant until an admin
# approves it (accessapi.py writes the allow override). Everything else stays on by default.
AI_FEATURES = ("ask", "voice")
APPROVED_REASON = "Approved AI access"
PLANS = {"pilot": {"features": {f: f not in AI_FEATURES for f in FEATURES}, "limits": dict(DEFAULT_LIMITS)}}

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


def resolve(store, tenant_id: str, shop_id: str | None = None, device_id: str | None = None, now: float | None = None, hub: bool = False) -> dict:
    """`hub=True` is for a shop computer's own server: approval for the assistant lives on the Munshi server, which enforces it on every
    model call, so here the plan's default "AI off" is not applied; only an explicit deny override stops the shop's own screens."""
    now = time.time() if now is None else now
    tenant = store.get_tenant(tenant_id) or {}
    plan = PLANS.get(tenant.get("plan", "pilot"), PLANS["pilot"])
    features, limits, reasons = dict(plan["features"]), dict(plan["limits"]), {}
    if hub:
        features.update({f: True for f in AI_FEATURES})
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


def allowed(store, feature: str, tenant_id: str, shop_id: str | None = None, device_id: str | None = None, hub: bool = False) -> bool:
    return bool(resolve(store, tenant_id, shop_id, device_id, hub=hub)["features"].get(feature, False))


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
    if feature in AI_FEATURES and not why:          # not switched off by an operator: simply never approved
        return web.json_response({"error": "The AI assistant needs approval from Munshi. Request AI access from the Ask page.", "code": "ai_not_approved", "feature": feature}, status=403)
    message = f"{feature.replace('_', ' ').capitalize()} is turned off for this shop. Please contact Munshi support."
    return web.json_response({"error": message, "code": "feature_disabled", "feature": feature, **({"reason": why} if why else {})}, status=403)


def requires_feature(feature: str):
    """For handlers wrapped by @requires/@endpoint (request already holds the user). Checked on the server on every call."""
    def decorator(handler):
        @wraps(handler)
        async def wrapper(request: web.Request):
            from .api import SHOP, STORE, USER

            user = request[USER]
            if user.get("tenant_id"):
                resolved = resolve(request.app[STORE], user["tenant_id"], hub=request.app[SHOP].role != "cloud")
                if not resolved["features"].get(feature, False):
                    return deny_response(feature, resolved["reasons"])
            return await handler(request)
        for attr in ("required_roles",):
            if hasattr(handler, attr):
                setattr(wrapper, attr, getattr(handler, attr))
        return wrapper
    return decorator


def approve_ai(store, tenant_id: str, by: str) -> list[dict]:
    """Turn the assistant on for a tenant: a tenant-level allow override for each AI feature that is not already allowed this way."""
    have = {(o["feature"]) for o in active_ai_overrides(store, tenant_id)}
    return [set_override(store, tenant_id=tenant_id, feature=f, effect="allow", reason=APPROVED_REASON, set_by=by) for f in AI_FEATURES if f not in have]


def active_ai_overrides(store, tenant_id: str) -> list[dict]:
    return [o for o in list_overrides(store, tenant_id)
            if o["feature"] in AI_FEATURES and o["effect"] == "allow" and not o["shop_id"] and not o["device_id"] and o["reason"] == APPROVED_REASON]


def revoke_ai(store, tenant_id: str, by: str) -> int:
    """Take the approval back: revoke the allow overrides approve_ai wrote. Returns how many were revoked."""
    return sum(1 for o in active_ai_overrides(store, tenant_id) if clear_override(store, o["id"], tenant_id, by))

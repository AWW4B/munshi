"""Systoso staff endpoints that back the console panels which used to show sample data (docs/blueprint/03 section 2.3)."""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timedelta

from aiohttp import web
from munshi_protocol import CATALOG_VERSION

from .account import plan_price, plans
from .api import AICONFIG, MESSAGING, SHOP, STORE, TELEMETRY, USER, _error, _json_body, requires
from .prompts import PROMPT_VERSION
from .reminders import shop_tz

DAY = 86400


def _midnight(days_ago: int = 0) -> float:
    local = datetime.now(shop_tz())
    start = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
    return start.timestamp()


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]


@requires("staff", "admin")
async def ai_requests(request: web.Request) -> web.Response:
    """The AI request log for staff: when, which customer, how it was answered, how long, what it cost, and the error if it failed.
    Never the question or the answer: what an owner asked is theirs, and staff diagnose from the shape of the request."""
    store = request.app[STORE]
    status = request.query.get("status", "all")
    if status not in {"all", "problems"}:
        return _error(400, "status must be all or problems.")
    try:
        limit = max(1, min(int(request.query.get("limit", "100")), 300))
    except ValueError:
        return _error(400, "limit must be a number.")
    where = " WHERE status NOT IN ('ok', 'chat', 'draft', 'confirm', 'clarify', 'unsupported', 'quota')" if status == "problems" else ""
    rows = store._all("SELECT id, created_at, tenant_id, channel, route, status, provider, model, input_tokens, output_tokens, total_ms, cost_usd, error, retries "
                      f"FROM ai_requests{where} ORDER BY created_at DESC LIMIT ?", (limit,))
    names: dict[str, str] = {}
    for row in rows:
        tid = row["tenant_id"]
        if tid and tid not in names:
            tenant = store.get_tenant(tid)
            names[tid] = tenant["name"] if tenant else tid
        row["tenant"] = names.get(tid, "-")
        row.pop("tenant_id", None)
    return web.json_response({"requests": rows, "count": len(rows)})


@requires("staff", "admin")
async def overview(request: web.Request) -> web.Response:
    store = request.app[STORE]
    today = _midnight()
    todays = store._all("SELECT status, total_ms FROM ai_requests WHERE created_at >= ?", (today,))
    week = store._one("SELECT COALESCE(SUM(user_corrected), 0) AS corrected, COALESCE(SUM(needed_confirmation), 0) AS confirmed FROM ai_requests WHERE created_at >= ?", (_midnight(6),))
    series = [store._one("SELECT COUNT(*) AS n FROM ai_requests WHERE created_at >= ? AND created_at < ?", (_midnight(i), _midnight(i - 1) if i else time.time() + 1))["n"] for i in range(6, -1, -1)]
    return web.json_response({
        "questionsToday": len(todays), "failedToday": sum(1 for r in todays if r["status"] in {"error", "offline"}),
        "p95Seconds": round(_p95([r["total_ms"] / 1000 for r in todays if r["total_ms"] is not None]), 2),
        "confirmRejectRate": round(week["corrected"] / week["confirmed"], 3) if week["confirmed"] else 0.0, "series": series})


@requires("staff", "admin")
async def messaging(request: web.Request) -> web.Response:
    shop, provider = request.app[SHOP], request.app[MESSAGING]
    week = shop.reminder_stats(time.time() - 7 * DAY)
    sent = sum(week.get(k, 0) for k in ("sent", "delivered", "read", "failed"))
    rate = (lambda n: round(n / sent, 3)) if sent else (lambda n: 0.0)
    status = await provider.status()
    month = shop.sent_by_template(time.time() - 30 * DAY)
    templates = [{"name": t["name"], "language": {"ur": "Urdu", "en": "English"}.get(t.get("language", "")[:2], t.get("language", "")), "status": t["status"],
                  "sent": month if t["name"] == os.environ.get("WHATSAPP_REMINDER_TEMPLATE") else 0} for t in status.templates]
    failures = [{"when": f["created_at"], "shop": f["shop"], "reason": f["error"] or "Unknown"} for f in shop.reminder_failures(time.time() - 30 * DAY)]
    return web.json_response({"window": {"delivered": rate(week.get("delivered", 0) + week.get("read", 0)), "read": rate(week.get("read", 0)), "failed": rate(week.get("failed", 0))},
                              "templates": templates, "failures": failures, "provider": provider.name, "configured": provider.configured})


@requires("staff", "admin")
async def quality(request: web.Request) -> web.Response:
    store, config, telemetry = request.app[STORE], request.app[AICONFIG], request.app[TELEMETRY]
    since = time.time() - 30 * DAY
    q = telemetry.quality_summary(since)
    times = [r["total_ms"] / 1000 for r in store._all("SELECT total_ms FROM ai_requests WHERE created_at >= ? AND total_ms IS NOT NULL", (since,))]
    latest = store._one("SELECT cases, passed, mode, model FROM eval_runs WHERE finished_at IS NOT NULL ORDER BY created_at DESC LIMIT 1")
    n = q["requests"]
    metrics = [
        {"label": "Questions understood without a correction", "value": f"{1 - q['corrections'] / n:.1%}" if n else "-", "target": "95% or better", "ok": not n or (1 - q["corrections"] / n) >= 0.95},
        {"label": "Asked to confirm before acting", "value": f"{q['confirmations'] / n:.1%}" if n else "-", "target": "Tracked", "ok": True},
        {"label": "Speech recognition confidence (average)", "value": f"{q['stt_confidence']:.0%}" if q["stt_confidence"] else "-", "target": f"{config.policy.stt_min:.0%} or higher",
         "ok": not q["stt_confidence"] or q["stt_confidence"] >= config.policy.stt_min},
        {"label": "Reply time (p95)", "value": f"{_p95(times):.1f} s" if times else "-", "target": "8 s or lower", "ok": not times or _p95(times) <= 8},
        {"label": "Failed requests", "value": str(q["failed"]), "target": "Tracked", "ok": True},
    ]
    if latest and latest["cases"]:
        metrics.append({"label": f"Latest evaluation ({latest['model'] or latest['mode']})", "value": f"{latest['passed'] / latest['cases']:.1%}", "target": "Tracked", "ok": True})
    return web.json_response({"versions": {"planner": config.primary.model, "catalogue": f"catalogue v{CATALOG_VERSION}", "prompt": f"prompt {PROMPT_VERSION}",
                                           "asr": config.stt.model if config.stt.configured else "browser speech"}, "metrics": metrics})


@requires("staff", "admin")
async def billing(request: web.Request) -> web.Response:
    store, telemetry = request.app[STORE], request.app[TELEMETRY]
    month_start = datetime.now(shop_tz()).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    rate = os.environ.get("MUNSHI_USD_PKR")
    try:
        factor = float(rate) if rate else None
    except ValueError:
        factor = None
    cost_by = {c["tenant_id"]: c["cost_usd"] or 0.0 for c in telemetry.cost_by_tenant(month_start)}
    rows = [{"name": t["name"], "cost": round(cost_by.get(t["id"], 0.0) * (factor or 1), 2), "price": plan_price(t["plan"])} for t in store.list_tenants()]
    currency = "PKR" if factor else "USD"
    return web.json_response({"plans": plans(), "costPerTenant": rows, "currency": currency,
                              "note": "" if factor else "Costs are in US dollars. Set MUNSHI_USD_PKR to show rupees next to plan prices."})


@requires("admin")
async def list_staff(request: web.Request) -> web.Response:
    store = request.app[STORE]
    return web.json_response({"items": store.list_staff_users()})


@requires("admin")
async def create_staff(request: web.Request) -> web.Response:
    store = request.app[STORE]
    body = await _json_body(request)
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    role = str(body.get("role") or "staff").strip().lower()
    if role not in ("staff", "admin"):
        return _error(400, "Role must be 'staff' or 'admin'.")
    if not 3 <= len(username) <= 32 or not re.match(r"^[A-Za-z0-9_\-\.]{3,32}$", username):
        return _error(400, "Username must be 3-32 characters.")
    from .security import MIN_PASSWORD_LENGTH, hash_password
    if len(password) < MIN_PASSWORD_LENGTH:
        return _error(400, f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if store.user_by_username(username):
        return _error(409, "That username already exists.")
    user = store.create_user(None, username, hash_password(password), role)
    store.audit("admin.create_operator", {"username": username, "role": role}, actor_id=request[USER]["id"])
    return web.json_response({"id": user["id"], "username": user["username"], "role": user["role"]}, status=201)


@requires("admin")
async def set_staff_active(request: web.Request) -> web.Response:
    store = request.app[STORE]
    user_id = request.match_info["user_id"]
    target = store.get_user(user_id)
    if not target or target["tenant_id"] is not None:
        return _error(404, "Operator user not found.")
    if target["id"] == request[USER]["id"]:
        return _error(400, "Cannot change your own active status.")
    body = await _json_body(request)
    active = bool(body.get("active"))
    store.set_user_active(user_id, active)
    store.audit("admin.set_operator_active", {"user_id": user_id, "active": active}, actor_id=request[USER]["id"])
    return web.json_response({"ok": True, "active": active})


def add_admin_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/admin/requests", ai_requests)
    r.add_get("/api/admin/overview", overview)
    r.add_get("/api/admin/messaging", messaging)
    r.add_get("/api/admin/quality", quality)
    r.add_get("/api/admin/billing", billing)
    r.add_get("/api/admin/staff", list_staff)
    r.add_post("/api/admin/staff", create_staff)
    r.add_post("/api/admin/staff/{user_id}/active", set_staff_active)

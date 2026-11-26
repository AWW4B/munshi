"""Systoso staff endpoints that back the console panels which used to show sample data (docs/blueprint/03 section 2.3)."""

from __future__ import annotations

import math
import os
import re
import time
from datetime import datetime, timedelta

from aiohttp import web
from munshi_protocol import CATALOG_VERSION

from .account import plan_price, plans
from .accessapi import add_access_routes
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
    """The short AI request list on the Audit page: when, which customer, how it was answered, how long, what it cost, and the error.
    The full log, with the question and the reply, is /api/admin/ai/requests."""
    store, logs = request.app[STORE], request.app[TELEMETRY].store   # AI usage lives in the Logs database in production
    status = request.query.get("status", "all")
    if status not in {"all", "problems"}:
        return _error(400, "status must be all or problems.")
    try:
        limit = max(1, min(int(request.query.get("limit", "100")), 300))
    except ValueError:
        return _error(400, "limit must be a number.")
    where = " WHERE channel <> 'agent'" + (" AND status NOT IN ('ok', 'chat', 'draft', 'confirm', 'clarify', 'unsupported', 'quota')" if status == "problems" else "")
    rows = logs._all("SELECT id, created_at, tenant_id, channel, route, status, provider, model, input_tokens, output_tokens, total_ms, cost_usd, error, retries "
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


# ---------------------------------------------------------------------------- the AI log: what shop computers reported (see agentproxy.requests_report)
FAILED = ("error", "offline")
PROBLEM_STATUSES = ("error", "offline", "unsupported", "quota", "rejected")
LIST_COLUMNS = ("id, created_at, tenant_id, shop_id, user_id, user_label, channel, route, status, model, input_tokens, output_tokens, cached_tokens, cost_usd, ttft_ms, total_ms, "
                "stt_ms, tts_ms, needed_confirmation, user_corrected, feedback, query, output, error")


def _pct(values: list[float], q: float) -> float | None:
    """The q-th percentile by nearest rank (so p50 of 1..4 is 2), or None when there is nothing to measure."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1))]


def _day_start(text: str, end: bool = False) -> float | None:
    """A date (YYYY-MM-DD, in the shop timezone) or epoch seconds, as the first instant of that day (of the next day when end is set)."""
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    try:
        day = datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=shop_tz())
    except ValueError:
        return None
    return (day + timedelta(days=1 if end else 0)).timestamp()


def _names(store) -> tuple[dict, dict]:
    tenants = {t["id"]: t["name"] for t in store._all("SELECT id, name FROM tenants")}
    shops = {s["id"]: {"name": s["name"], "tenant_id": s["tenant_id"]} for s in store._all("SELECT id, name, tenant_id FROM shops")}
    return tenants, shops


def _short(text, n: int = 140) -> str | None:
    if text is None:
        return None
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


@requires("staff", "admin")
async def ai_request_list(request: web.Request) -> web.Response:
    """Every AI request a shop computer reported, newest first, with filters and pages. The proxy's per-call rows are not listed here."""
    store, logs, q = request.app[STORE], request.app[TELEMETRY].store, request.query
    where, params = ["channel <> 'agent'"], []
    if shop := q.get("shop"):
        where.append("shop_id = ?")
        params.append(shop[:64])
    status = q.get("status", "")
    if status == "problems":
        where.append(f"status IN ({', '.join('?' * len(PROBLEM_STATUSES))})")
        params += PROBLEM_STATUSES
    elif status and status != "all":
        where.append("status = ?")
        params.append(status[:24])
    if (channel := q.get("channel")) and channel != "all":
        where.append("channel = ?")
        params.append(channel[:24])
    if (start := _day_start(q.get("from", ""))) is not None:
        where.append("created_at >= ?")
        params.append(start)
    if (end := _day_start(q.get("to", ""), end=True)) is not None:
        where.append("created_at < ?")
        params.append(end)
    if text := re.sub(r"[%_\\]", " ", (q.get("q") or "").strip().lower())[:80].strip():
        where.append("(LOWER(COALESCE(query, '')) LIKE ? OR LOWER(COALESCE(output, '')) LIKE ?)")
        params += [f"%{text}%"] * 2
    try:
        limit = max(1, min(int(q.get("limit", "50")), 200))
        page = max(1, int(q.get("page", "1")))
    except ValueError:
        return _error(400, "page and limit must be numbers.")
    clause = " WHERE " + " AND ".join(where)
    total = (logs._one(f"SELECT COUNT(*) AS n FROM ai_requests{clause}", tuple(params)) or {}).get("n") or 0
    rows = logs._all(f"SELECT {LIST_COLUMNS} FROM ai_requests{clause} ORDER BY created_at DESC LIMIT ? OFFSET ?", (*params, limit, (page - 1) * limit))
    tenants, shops = _names(store)
    items = [{"id": r["id"], "created_at": r["created_at"], "tenant": tenants.get(r["tenant_id"], "-"), "shop_id": r["shop_id"], "shop": (shops.get(r["shop_id"]) or {}).get("name") or "-",
              "user": r["user_label"] or r["user_id"] or "-", "channel": r["channel"], "route": r["route"], "status": r["status"], "model": r["model"], "question": _short(r["query"]),
              "reply": _short(r["output"] or r["error"]), "input_tokens": r["input_tokens"], "output_tokens": r["output_tokens"], "cached_tokens": r["cached_tokens"], "cost_usd": r["cost_usd"],
              "ttft_ms": r["ttft_ms"], "total_ms": r["total_ms"], "corrected": bool(r["user_corrected"]), "feedback": r["feedback"]} for r in rows]
    return web.json_response({"items": items, "total": int(total), "page": page, "limit": limit,
                              "shops": sorted(({"id": sid, "name": f"{s['name']} ({tenants.get(s['tenant_id'], '-')})"} for sid, s in shops.items()), key=lambda s: s["name"].lower()),
                              "statuses": [r["status"] for r in logs._all("SELECT DISTINCT status FROM ai_requests WHERE channel <> 'agent' ORDER BY status")]})


@requires("staff", "admin")
async def ai_request_detail(request: web.Request) -> web.Response:
    """One request in full: the question and reply as sent, every timing, why it asked to confirm, the error, the feedback, and its model calls.
    The proxy's own rows for the same customer around that time are shown as raw model calls."""
    store, logs = request.app[STORE], request.app[TELEMETRY].store
    row = logs._one("SELECT * FROM ai_requests WHERE id = ? AND channel <> 'agent'", (request.match_info["request_id"][:64],))
    if row is None:
        return _error(404, "That request was not found (it may be past the retention period).")
    tenants, shops = _names(store)
    calls = logs._all("SELECT component, provider, model, status, input_tokens, output_tokens, cached_tokens, ttft_ms, total_ms, retries, cost_usd, error, created_at FROM ai_calls "
                      "WHERE request_id = ? ORDER BY id", (row["id"],))
    start, end = row["created_at"] - (row["total_ms"] or 0) / 1000 - 10, row["created_at"] + 5
    raw = logs._all("SELECT id, created_at, status, model, input_tokens, output_tokens, total_ms, cost_usd, error FROM ai_requests "
                    "WHERE tenant_id = ? AND channel = 'agent' AND created_at >= ? AND created_at <= ? ORDER BY created_at LIMIT 50", (row["tenant_id"], start, end))
    keep = ("id", "created_at", "channel", "route", "status", "language", "query", "transcript", "output", "interpretation", "model", "provider", "input_tokens", "output_tokens", "cached_tokens",
            "cost_usd", "ttft_ms", "total_ms", "stt_ms", "tts_ms", "retries", "needed_confirmation", "confirmation_reason", "error", "user_corrected", "feedback", "prompt_version", "user_label", "user_id")
    return web.json_response({"request": {k: row.get(k) for k in keep}, "tenant": tenants.get(row["tenant_id"], "-"), "shop": (shops.get(row.get("shop_id")) or {}).get("name") or "-",
                              "calls": calls, "raw_calls": raw})


@requires("staff", "admin")
async def ai_metrics(request: web.Request) -> web.Response:
    """Per day for the last 30 days, and per shop for this month. Accuracy is the share of requests the owner did not correct."""
    store, logs = request.app[STORE], request.app[TELEMETRY].store
    month_start = datetime.now(shop_tz()).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    since = min(_midnight(29), month_start)
    rows = logs._all("SELECT created_at, tenant_id, shop_id, status, total_ms, ttft_ms, needed_confirmation, user_corrected, input_tokens, output_tokens, cost_usd "
                     "FROM ai_requests WHERE channel <> 'agent' AND created_at >= ? ORDER BY created_at LIMIT 200000", (since,))

    def summary(group: list[dict]) -> dict:
        n = len(group)
        corrected = sum(1 for r in group if r["user_corrected"])
        totals = [r["total_ms"] for r in group if r["total_ms"] is not None]
        ttfts = [r["ttft_ms"] for r in group if r["ttft_ms"] is not None]
        return {"questions": n, "failures": sum(1 for r in group if r["status"] in FAILED), "p50_ms": _pct(totals, 0.5), "p95_ms": _pct(totals, 0.95),
                "ttft_p50_ms": _pct(ttfts, 0.5), "ttft_p95_ms": _pct(ttfts, 0.95), "corrected": corrected, "accuracy": round(1 - corrected / n, 4) if n else None,
                "confirmations": sum(1 for r in group if r["needed_confirmation"]), "input_tokens": sum(r["input_tokens"] or 0 for r in group),
                "output_tokens": sum(r["output_tokens"] or 0 for r in group), "cost_usd": round(sum(r["cost_usd"] or 0 for r in group), 6)}

    days = []
    for ago in range(29, -1, -1):
        low, high = _midnight(ago), _midnight(ago - 1) if ago else time.time() + 1
        days.append({"date": datetime.fromtimestamp(low, shop_tz()).strftime("%Y-%m-%d"), "at": low, **summary([r for r in rows if low <= r["created_at"] < high])})
    tenants, shops = _names(store)
    by_shop: dict = {}
    for r in rows:
        if r["created_at"] >= month_start:
            by_shop.setdefault(r["shop_id"], []).append(r)
    month = [{"shop_id": sid, "shop": (shops.get(sid) or {}).get("name") or "-", "tenant": tenants.get((shops.get(sid) or {}).get("tenant_id") or group[0]["tenant_id"], "-"), **summary(group)}
             for sid, group in by_shop.items()]
    month.sort(key=lambda m: -m["questions"])
    return web.json_response({"days": days, "month": month, "total": summary([r for r in rows if r["created_at"] >= month_start])})


@requires("staff", "admin")
async def overview(request: web.Request) -> web.Response:
    store = request.app[TELEMETRY].store
    today = _midnight()
    todays = store._all("SELECT status, total_ms FROM ai_requests WHERE created_at >= ? AND channel <> 'agent'", (today,))
    week = store._one("SELECT COALESCE(SUM(user_corrected), 0) AS corrected, COALESCE(SUM(needed_confirmation), 0) AS confirmed FROM ai_requests WHERE created_at >= ? AND channel <> 'agent'", (_midnight(6),))
    series = [store._one("SELECT COUNT(*) AS n FROM ai_requests WHERE channel <> 'agent' AND created_at >= ? AND created_at < ?", (_midnight(i), _midnight(i - 1) if i else time.time() + 1))["n"] for i in range(6, -1, -1)]
    return web.json_response({
        "questionsToday": len(todays), "failedToday": sum(1 for r in todays if r["status"] in {"error", "offline"}),
        "p95Seconds": round(_p95([r["total_ms"] / 1000 for r in todays if r["total_ms"] is not None]), 2),
        "confirmRejectRate": round(week["corrected"] / week["confirmed"], 3) if week["confirmed"] else 0.0, "series": series})


@requires("staff", "admin")
async def messaging(request: web.Request) -> web.Response:
    shop, provider = request.app[SHOP], request.app[MESSAGING]
    cloud = shop.role == "cloud"          # reminders are shop data: the shared server holds no reminders table
    week = {} if cloud else shop.reminder_stats(time.time() - 7 * DAY)
    sent = sum(week.get(k, 0) for k in ("sent", "delivered", "read", "failed"))
    rate = (lambda n: round(n / sent, 3)) if sent else (lambda n: 0.0)
    status = await provider.status()
    month = 0 if cloud else shop.sent_by_template(time.time() - 30 * DAY)
    templates = [{"name": t["name"], "language": {"ur": "Urdu", "en": "English"}.get(t.get("language", "")[:2], t.get("language", "")), "status": t["status"],
                  "sent": month if t["name"] == os.environ.get("WHATSAPP_REMINDER_TEMPLATE") else 0} for t in status.templates]
    failures = [{"when": f["created_at"], "shop": f["shop"], "reason": f["error"] or "Unknown"} for f in ([] if cloud else shop.reminder_failures(time.time() - 30 * DAY))]
    return web.json_response({"window": {"delivered": rate(week.get("delivered", 0) + week.get("read", 0)), "read": rate(week.get("read", 0)), "failed": rate(week.get("failed", 0))},
                              "templates": templates, "failures": failures, "provider": provider.name, "configured": provider.configured})


@requires("staff", "admin")
async def quality(request: web.Request) -> web.Response:
    config, telemetry = request.app[AICONFIG], request.app[TELEMETRY]
    store = telemetry.store
    since = time.time() - 30 * DAY
    q = telemetry.quality_summary(since)
    times = [r["total_ms"] / 1000 for r in store._all("SELECT total_ms FROM ai_requests WHERE created_at >= ? AND channel <> 'agent' AND total_ms IS NOT NULL", (since,))]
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
    r.add_get("/api/admin/ai/requests", ai_request_list)
    r.add_get("/api/admin/ai/requests/{request_id}", ai_request_detail)
    r.add_get("/api/admin/ai/metrics", ai_metrics)
    add_access_routes(app)

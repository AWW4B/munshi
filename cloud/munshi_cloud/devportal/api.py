"""Developer portal HTTP API (/api/dev/*). Privacy rules, enforced here and tested:

  - Text of questions and answers is shown redacted (phones, CNIC, emails, card-like numbers, secrets) to dev_analyst and above.
  - Raw content needs dev_admin plus a written reason (8+ characters); every reveal is written to the append-only dev_audit.
  - Whatever the log-content mode stored is all there is: in "redacted" mode raw text was never kept, in "none" mode no text was kept.
  - Viewers see aggregates only. Nothing here returns a key, token or password hash.
"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace

from aiohttp import web

from ..api import AICONFIG, ASSISTANT, STORE, TELEMETRY
from ..telemetry import redact
from . import queries as Q
from .auth import DEV_AUTH, DEV_USER, RANK, ROLES, error, requires_dev

TEXT_FIELDS = ("query", "transcript", "output", "interpretation", "error")
EVAL_STATE = web.AppKey("dev_eval_state", dict)   # {"task": asyncio.Task}; a dict, because app keys cannot be reassigned after startup


def _window(request: web.Request, days: int = 7):
    return Q.window(request.query, days)


def _audit(request: web.Request, action: str, target: str | None = None, reason: str | None = None) -> None:
    request.app[DEV_AUTH].audit(request[DEV_USER]["id"], action, target, reason, request.remote)


def _clean(row: dict, *, limit: int | None = None) -> dict:
    for key in TEXT_FIELDS:
        if row.get(key):
            text = redact(row[key])
            row[key] = text[:limit] if limit else text
    return row


def _page(request: web.Request) -> tuple[int, int]:
    try:
        page = max(0, int(request.query.get("page", 0)))
        size = min(200, max(1, int(request.query.get("page_size", 50))))
    except ValueError:
        page, size = 0, 50
    return page, size


@requires_dev("dev_viewer")
async def summary(request: web.Request) -> web.Response:
    since, until = _window(request)
    return web.json_response({"from": since, "to": until, **Q.kpis(request.app[STORE], since, until)})


@requires_dev("dev_viewer")
async def timeseries(request: web.Request) -> web.Response:
    since, until = _window(request, 2)
    bucket = request.query.get("bucket") or ("hour" if until - since <= 2 * 86400 else "day")
    try:
        points = Q.timeseries(request.app[STORE], request.query.get("metric", "requests"), bucket, since, until)
    except ValueError as exc:
        return error(400, str(exc))
    return web.json_response({"bucket": bucket, "points": points})


@requires_dev("dev_analyst")
async def requests_list(request: web.Request) -> web.Response:
    since, until = _window(request, 7)
    privacy = request.app[TELEMETRY].privacy
    full_text_search = RANK[request[DEV_USER]["role"]] >= RANK["dev_admin"] or privacy.log_content == "redacted"   # searching raw text would reveal it by inference
    if request.query.get("q") and not full_text_search:
        return error(403, "Searching text needs the admin role while raw text is stored.")
    page, size = _page(request)
    out = Q.request_list(request.app[STORE], request.query, since, until, allow_text_search=full_text_search, page=page, page_size=size)
    out["items"] = [_clean(r, limit=160) for r in out["items"]]
    return web.json_response(out)


@requires_dev("dev_analyst")
async def request_one(request: web.Request) -> web.Response:
    store, user = request.app[STORE], request[DEV_USER]
    row = Q.request_detail(store, request.match_info["request_id"])
    if row is None:
        return error(404, "Request not found.")
    privacy = request.app[TELEMETRY].privacy
    row["content_mode"] = privacy.log_content
    row["config"] = {"provider": row["provider"], "model": row["model"], "temperature": row.get("temperature"), "prompt_version": row.get("prompt_version")}
    ids = row["memory_used"]
    ciphertext = {key: row.pop(f"{key}_ct", None) for key in ("query", "transcript", "interpretation", "output")}      # bytes never leave this function
    month = row.pop("key_month", None)
    recorder = request.app[TELEMETRY].recorder
    if request.query.get("reveal") == "1":
        if RANK[user["role"]] < RANK["dev_admin"]:
            return error(403, "Only an admin can view raw content.")
        reason = request.query.get("reason", "").strip()
        if len(reason) < 8:
            return error(400, "Say why you need the raw content (at least 8 characters). The reason is recorded.")
        _audit(request, "request.reveal", row["id"], reason)            # written BEFORE anything is decrypted
        row["revealed"] = True
        vault = request.app[TELEMETRY].vault
        for key, blob in ciphertext.items():
            if blob is not None and vault is not None:
                try:
                    row[key] = vault.open(blob, f"{row['id']}|{key}", month)
                except Exception:  # noqa: BLE001 - a key that is gone or damaged leaves the redacted text in place
                    pass
        row["trace"] = recorder.load(row["id"], reveal=True)
        row["memory_items"] = [dict(m) for m in (store._all(f"SELECT id, layer, key, content, status FROM memory_items WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else [])]
    else:
        _clean(row)
        row["revealed"] = False
        row["trace"] = recorder.load(row["id"], reveal=False)
    return web.json_response(row)


@requires_dev("dev_viewer")
async def usage(request: web.Request) -> web.Response:
    since, until = _window(request, 30)
    try:
        return web.json_response({"items": Q.usage_by(request.app[STORE], request.match_info["group"], since, until)})
    except ValueError as exc:
        return error(404, str(exc))


@requires_dev("dev_viewer")
async def performance(request: web.Request) -> web.Response:
    since, until = _window(request)
    return web.json_response(Q.performance(request.app[STORE], since, until))


@requires_dev("dev_viewer")
async def errors(request: web.Request) -> web.Response:
    since, until = _window(request)
    return web.json_response(Q.errors(request.app[STORE], since, until))


@requires_dev("dev_viewer")
async def quality(request: web.Request) -> web.Response:
    since, until = _window(request, 30)
    return web.json_response(Q.quality(request.app[STORE], since, until))


@requires_dev("dev_viewer")
async def evals(request: web.Request) -> web.Response:
    return web.json_response({"items": Q.eval_runs(request.app[STORE]), "running": bool(request.app[EVAL_STATE].get("task")) and not request.app[EVAL_STATE]["task"].done()})


@requires_dev("dev_viewer")
async def eval_one(request: web.Request) -> web.Response:
    detail = Q.eval_detail(request.app[STORE], request.match_info["run_id"])
    return web.json_response(detail) if detail else error(404, "Run not found.")


@requires_dev("dev_admin")
async def eval_start(request: web.Request) -> web.Response:
    from ..evals.runner import run as run_evals

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    mode = (body or {}).get("mode", "offline")
    if mode not in ("offline", "live"):
        return error(400, "mode must be offline or live.")
    if mode == "live" and not request.app[AICONFIG].primary.configured:
        return error(400, "Live mode needs the primary model's API key. Nothing was run.")
    task = request.app[EVAL_STATE].get("task")
    if task and not task.done():
        return error(409, "An evaluation is already running.")
    store = request.app[STORE]
    request.app[EVAL_STATE]["task"] = asyncio.create_task(run_evals(mode, None, None, persist=store))
    _audit(request, "eval.start", mode)
    return web.json_response({"ok": True, "mode": mode}, status=202)


@requires_dev("dev_viewer")
async def compactions(request: web.Request) -> web.Response:
    return web.json_response({"items": Q.compactions(request.app[STORE])})


@requires_dev("dev_viewer")
async def config(request: web.Request) -> web.Response:
    """The AI configuration as the server sees it: which components are configured, never a credential."""
    return web.json_response(request.app[AICONFIG].describe())


# ---------------------------------------------------------------- admin: settings, audit, developers


@requires_dev("dev_admin")
async def settings_get(request: web.Request) -> web.Response:
    privacy = request.app[TELEMETRY].privacy
    return web.json_response({"log_content": privacy.log_content, "retention_days": privacy.retention_days, "memory_retention_days": privacy.memory_retention_days})


@requires_dev("dev_admin")
async def settings_set(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return error(400, "Body must be a JSON object.")
    if not isinstance(body, dict):
        return error(400, "Body must be a JSON object.")
    telemetry, auth = request.app[TELEMETRY], request.app[DEV_AUTH]
    changes = {}
    if "log_content" in body:
        if body["log_content"] not in ("full", "redacted", "none"):
            return error(400, "log_content must be full, redacted or none.")
        changes["log_content"] = body["log_content"]
    if "retention_days" in body:
        if isinstance(body["retention_days"], bool) or not isinstance(body["retention_days"], int) or not 1 <= body["retention_days"] <= 365:
            return error(400, "retention_days must be a whole number from 1 to 365.")
        changes["retention_days"] = body["retention_days"]
    if not changes:
        return error(400, "Nothing to change.")
    before = {k: getattr(telemetry.privacy, k) for k in changes}
    telemetry.privacy = replace(telemetry.privacy, **changes)
    for key, value in changes.items():
        auth.set_setting(key, str(value))
    _audit(request, "settings.change", json.dumps({"from": before, "to": changes}))
    return await settings_get(request)


@requires_dev("dev_admin")
async def audit_get(request: web.Request) -> web.Response:
    return web.json_response({"items": request.app[DEV_AUTH].audit_entries()})


@requires_dev("dev_admin")
async def users_list(request: web.Request) -> web.Response:
    return web.json_response({"items": request.app[DEV_AUTH].users(), "roles": list(ROLES)})


@requires_dev("dev_admin")
async def users_create(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return error(400, "Body must be a JSON object.")
    try:
        user = await asyncio.to_thread(request.app[DEV_AUTH].create_user, str(body.get("username", "")).strip(), str(body.get("password", "")), str(body.get("role", "")))
    except ValueError as exc:
        return error(409 if "taken" in str(exc) else 400, str(exc))
    _audit(request, "developer.create", f"{user['username']} ({user['role']})")
    return web.json_response(user, status=201)


@requires_dev("dev_admin")
async def users_active(request: web.Request) -> web.Response:
    auth, actor = request.app[DEV_AUTH], request[DEV_USER]
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    target_id = request.match_info["user_id"]
    if not isinstance(body, dict) or not isinstance(body.get("active"), bool):
        return error(400, "Send {\"active\": true|false}.")
    target = next((u for u in auth.users() if u["id"] == target_id), None)
    if target is None:
        return error(404, "Developer not found.")
    if target_id == actor["id"] and not body["active"]:
        return error(409, "You cannot deactivate yourself.")
    if not body["active"] and target["role"] == "dev_admin" and auth.admins_active() <= 1:
        return error(409, "That is the last active admin.")
    auth.set_active(target_id, body["active"])
    _audit(request, "developer.activate" if body["active"] else "developer.deactivate", target["username"])
    return web.json_response({"ok": True})


# ---------------------------------------------------------------- near real time


@requires_dev("dev_viewer")
async def stream(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events: a batch of the newest requests every few seconds (metadata only, no text)."""
    try:
        interval = min(30.0, max(0.2, float(request.query.get("interval", 5))))
    except ValueError:
        interval = 5.0
    response = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    await response.prepare(request)
    store, last = request.app[STORE], time.time()
    try:
        while True:
            rows = store._all("SELECT id, created_at, status, language, model, total_ms, ttft_ms, input_tokens, output_tokens, channel FROM ai_requests WHERE created_at > ? ORDER BY created_at LIMIT 200", (last,))
            if rows:
                last = rows[-1]["created_at"]
            await response.write(f"data: {json.dumps({'now': time.time(), 'items': rows})}\n\n".encode())
            await asyncio.sleep(interval)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    return response

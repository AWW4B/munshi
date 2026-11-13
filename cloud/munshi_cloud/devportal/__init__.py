"""Developer monitoring portal: a plugin. Enable with MUNSHI_PLUGINS=munshi_cloud.devportal and MUNSHI_DEV_PORTAL=1.

Own authentication, roles and audit trail (auth.py); read-only analytics over the request log (queries.py); the HTTP API (api.py);
and a separate interface at /dev/ (static/dev/). The shop and staff applications are unaware of it.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from aiohttp import web

from ..api import STORE, TELEMETRY
from . import api as handlers
from .auth import DEV_AUTH, DevAuth, enabled, ip_allowed, login, logout, me

log = logging.getLogger("munshi.devportal")
STATIC = Path(__file__).resolve().parents[1] / "static" / "dev"


def setup(app: web.Application) -> None:
    if not enabled():
        log.info("developer portal installed but not enabled (set MUNSHI_DEV_PORTAL=1)")
        return
    auth = DevAuth(app[STORE])
    app[DEV_AUTH] = auth
    app[handlers.EVAL_STATE] = {}
    # Settings saved from the portal override the environment, so a retention or logging change survives a restart.
    telemetry, saved = app[TELEMETRY], {}
    if (mode := auth.get_setting("log_content")) in ("full", "redacted", "none"):
        saved["log_content"] = mode
    if (days := auth.get_setting("retention_days")) and days.isdigit():
        saved["retention_days"] = int(days)
    if saved:
        telemetry.privacy = replace(telemetry.privacy, **saved)

    r = app.router
    r.add_post("/api/dev/auth/login", login)
    r.add_post("/api/dev/auth/logout", logout)
    r.add_get("/api/dev/me", me)
    r.add_get("/api/dev/summary", handlers.summary)
    r.add_get("/api/dev/timeseries", handlers.timeseries)
    r.add_get("/api/dev/requests", handlers.requests_list)
    r.add_get("/api/dev/requests/{request_id}", handlers.request_one)
    r.add_get("/api/dev/usage/{group}", handlers.usage)
    r.add_get("/api/dev/performance", handlers.performance)
    r.add_get("/api/dev/errors", handlers.errors)
    r.add_get("/api/dev/quality", handlers.quality)
    r.add_get("/api/dev/evals", handlers.evals)
    r.add_get("/api/dev/evals/{run_id}", handlers.eval_one)
    r.add_post("/api/dev/evals/run", handlers.eval_start)
    r.add_get("/api/dev/memory/compactions", handlers.compactions)
    r.add_get("/api/dev/config", handlers.config)
    r.add_get("/api/dev/settings", handlers.settings_get)
    r.add_post("/api/dev/settings", handlers.settings_set)
    r.add_get("/api/dev/audit", handlers.audit_get)
    r.add_get("/api/dev/users", handlers.users_list)
    r.add_post("/api/dev/users", handlers.users_create)
    r.add_post("/api/dev/users/{user_id}/active", handlers.users_active)
    r.add_get("/api/dev/stream", handlers.stream)

    async def page(request: web.Request) -> web.FileResponse:
        if not ip_allowed(request.remote):
            raise web.HTTPNotFound()
        return web.FileResponse(STATIC / "index.html")

    @web.middleware
    async def guard_static(request: web.Request, handler):
        if request.path.startswith("/dev/") and not ip_allowed(request.remote):
            raise web.HTTPNotFound()
        return await handler(request)

    app.middlewares.append(guard_static)
    r.add_get("/dev/", page)
    r.add_static("/dev/", STATIC)
    log.info("developer portal enabled at /dev/")

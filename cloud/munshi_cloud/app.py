"""Application factory and settings."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from .api import HUB, LIMITER, PLANNER, STORE, RateLimiter, add_routes
from .gateway import AgentHub, UpdateOffer
from .planner import Planner
from .store import Store

STATIC_DIR = Path(__file__).resolve().parent / "static"


@dataclass
class Settings:
    db_path: str = "munshi-cloud.sqlite"
    host: str = "127.0.0.1"
    port: int = 8080
    min_agent_version: str = "1.0.0"
    agent_update: UpdateOffer | None = None
    llm_enabled: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        update = None
        if os.environ.get("MUNSHI_AGENT_UPDATE_VERSION"):
            update = UpdateOffer(
                os.environ["MUNSHI_AGENT_UPDATE_VERSION"], os.environ["MUNSHI_AGENT_UPDATE_URL"], os.environ["MUNSHI_AGENT_UPDATE_SHA256"]
            )
        return cls(
            db_path=os.environ.get("MUNSHI_DB_PATH", cls.db_path),
            host=os.environ.get("MUNSHI_HOST", cls.host),
            port=int(os.environ.get("MUNSHI_PORT", cls.port)),
            min_agent_version=os.environ.get("MUNSHI_MIN_AGENT_VERSION", cls.min_agent_version),
            agent_update=update,
            llm_enabled=bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")),
        )


@web.middleware
async def security_headers(request: web.Request, handler):
    response = await handler(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


def create_app(settings: Settings, planner: Planner | None = None, store: Store | None = None) -> web.Application:
    app = web.Application(middlewares=[security_headers], client_max_size=64 * 1024)
    app[STORE] = store or Store(settings.db_path)
    app[HUB] = AgentHub(app[STORE], settings.min_agent_version, settings.agent_update)
    if planner is None:
        client = None
        if settings.llm_enabled:
            import anthropic

            client = anthropic.AsyncAnthropic()
        planner = Planner(client)
    app[PLANNER] = planner
    app[LIMITER] = RateLimiter()
    add_routes(app)
    app.router.add_get("/agent/ws", app[HUB].handle)
    app.router.add_get("/", _root)
    app.router.add_get("/app/", _page("app"))
    app.router.add_get("/admin/", _page("admin"))
    app.router.add_static("/app/", STATIC_DIR / "app")
    app.router.add_static("/admin/", STATIC_DIR / "admin")
    app.router.add_static("/common/", STATIC_DIR / "common")
    return app


async def _root(_: web.Request) -> web.Response:
    raise web.HTTPFound("/app/")


def _page(name: str):
    async def handler(_: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / name / "index.html")

    return handler


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

"""Application factory and settings."""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from aiohttp import web

from .account import add_account_routes
from .adminapi import add_admin_routes
from .aiconfig import AIConfig, load_ai_config
from . import shared_state
from .api import AICONFIG, ASSISTANT, LIMITER, LOGS, MESSAGING, POS, SHOP, SPEECH, STORE, TELEMETRY, RateLimiter, add_routes
from .agentproxy import AGENT_LLM, add_agent_proxy_routes
from .relay import add_relay_routes
from .posport import PosPort
from .clientip import client_ip_middleware
from .db import open_logs_database
from .logstore import LogStore
from .assistant import Assistant
from .devices.api import add_device_routes
from .kms import build_kms
from .site import add_site_routes
from . import sync
from .records import add_record_routes
from .quicklogin import add_quick_login_routes
from .support import add_support_routes
from .observability import ContentVault
from .devices.service import DeviceService, RedisReplayCache
from .llm import LLMClient
from .imports import add_import_routes
from .jobs import setup_jobs
from .logsafe import install as install_log_filter
from .messaging import build_provider
from .reminders import add_reminder_routes
from .shopapi import add_shop_routes
from .shopdata import ShopData
from .agentspeech import add_agent_speech_routes
from .khataapi import add_khata_cloud_routes, add_khata_routes
from .speech import SpeechService
from .store import Store
from .telemetry import Telemetry

STATIC_DIR = Path(__file__).resolve().parent / "static"


@dataclass
class Settings:
    db_path: str = "munshi-cloud.sqlite"
    host: str = "127.0.0.1"
    port: int = 8080
    engine: str | None = None          # "sqlite" forces a local file (scratch databases); otherwise MUNSHI_DATABASE_URL decides
    role: str = "hub"                  # "hub": a shop computer, which holds the shop's books. "cloud": the shared server, which must not.

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=os.environ.get("MUNSHI_DB_PATH", cls.db_path),
            host=os.environ.get("MUNSHI_HOST", cls.host),
            port=int(os.environ.get("MUNSHI_PORT", cls.port)),
            role=os.environ.get("MUNSHI_ROLE", cls.role).strip().lower() or cls.role,
        )


@web.middleware
async def security_headers(request: web.Request, handler):
    response = await handler(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@web.middleware
async def json_errors(request: web.Request, handler):
    """An unexpected exception becomes a JSON 500 with a fixed message. The details go to the log (which scrubs secrets), never to the client."""
    try:
        return await handler(request)
    except (web.HTTPException, asyncio.CancelledError):
        raise
    except Exception:  # noqa: BLE001 - this is the last line of defence
        logging.getLogger("munshi.http").exception("unhandled error on %s %s", request.method, request.path)
        if request.path.startswith(("/api/", "/webhooks/")):
            return web.json_response({"error": "Something went wrong on our side. Please try again."}, status=500)
        raise


def create_app(settings: Settings, store: Store | None = None, ai_config: AIConfig | None = None, llm=None, manager_llm=None,
               compaction_llm=None, speech: SpeechService | None = None, messaging=None) -> web.Application:
    """Build the application. Every collaborator can be injected, which is how the tests run with no network:
    `llm` replaces the primary model client, and the memory supervisor and compaction engine default to the same one."""
    cloud = settings.role == "cloud"       # the shared server: accounts, licences, devices, AI proxy, audit. No shop books.
    # Behind Caddy every connection comes from 127.0.0.1. The client-IP middleware goes FIRST, so every later
    # middleware and handler -- rate limits, audit, the developer portal's allow-list, the agent WebSocket gateway --
    # sees the real caller. Cloud only: the shop computer's hub is never behind a proxy (see clientip.py).
    middlewares = [security_headers, json_errors, sync.consistency]
    if cloud:
        middlewares.insert(0, client_ip_middleware())
    # Uploads (audio, images, CSV) need room; JSON routes enforce their own 64 KB limit in api._json_body.
    app = web.Application(middlewares=middlewares, client_max_size=11 * 1024 * 1024)
    config = ai_config or load_ai_config()
    owns_store = store is None
    logs = None
    if owns_store and (logs_db := open_logs_database()) is not None:
        logs = LogStore(logs_db)           # AI usage and the query log go to the second database, off the request thread
    app[STORE] = store = store or Store(settings.db_path, settings.engine, logs=logs)
    app[LOGS] = logs
    if owns_store:      # a store the caller supplied stays the caller's to close
        async def close_store(_app):
            store.close()
            if logs is not None:
                logs.close()

        app.on_cleanup.append(close_store)
    # The shop's POS data. On a shop computer the shop server gives this its POS agent when it starts (hub/server.py);
    # on the shared cloud server it stays empty, because shop data never reaches the cloud.
    app[POS] = pos = PosPort()
    primary = llm or LLMClient(config.primary, "primary")
    app[AICONFIG] = config
    app[SPEECH] = speech or SpeechService(config)
    vault = None
    try:        # raw request text is only ever stored encrypted; without a key service the log keeps the redacted form only
        vault = ContentVault(logs or store, build_kms())
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("munshi.app").warning("request content encryption is unavailable (%s: %s); raw text will not be stored", type(exc).__name__, str(exc)[:120])
    app[TELEMETRY] = telemetry = Telemetry(logs or store, config.privacy, vault)
    app[SHOP] = shop = ShopData(store, role=settings.role)
    app[ASSISTANT] = assistant = Assistant(
        store=store, pos=pos, config=config, primary=primary,
        manager_llm=manager_llm or llm or LLMClient(config.memory_manager, "memory_manager"),
        compaction_llm=compaction_llm or llm or LLMClient(config.compaction, "compaction"),
        speech=app[SPEECH], telemetry=telemetry, shop=shop)
    app[LIMITER] = RateLimiter()
    redis_client = None
    if url := shared_state.redis_url():      # several API processes: shared limits instead of per-process ones
        redis_client = shared_state.connect(url)
        app[LIMITER] = shared_state.RedisLimiter(redis_client, app[LIMITER])
        app.on_cleanup.append(lambda _: redis_client.aclose())
    telemetry.purge()
    app.on_cleanup.append(lambda _: assistant.drain())
    app[MESSAGING] = messaging or build_provider()
    add_routes(app)
    if cloud:
        # The AI proxy shop computers use, with the key that lives only on this server; and how an owner links one.
        app[AGENT_LLM] = LLMClient(config.primary, "agent")
        add_agent_proxy_routes(app)
        add_agent_speech_routes(app)
        add_khata_cloud_routes(app)
        add_relay_routes(app)
    if not cloud:                          # the shop's books, its reminders and its own tables live on the shop computer
        add_shop_routes(app)
        add_reminder_routes(app)
    add_account_routes(app)
    add_quick_login_routes(app)
    add_admin_routes(app)
    devices_service = DeviceService(store, attestation=os.environ.get("MUNSHI_DEVICE_ATTESTATION", "none").strip().lower())
    if redis_client is not None:
        devices_service.replay = RedisReplayCache(redis_client, devices_service.replay)
    add_device_routes(app, devices_service)
    if not cloud:
        add_import_routes(app)
        add_record_routes(app)
        add_khata_routes(app)
    sync.install(app, store)
    setup_jobs(app)
    # Optional plugins (for example the developer portal). A plugin that is listed but cannot load stops startup: a security
    # feature that silently fails to install is worse than one that refuses to start.
    for name in filter(None, (n.strip() for n in os.environ.get("MUNSHI_PLUGINS", "").split(","))):
        importlib.import_module(name).setup(app)
    add_site_routes(app)
    add_support_routes(app)
    app.router.add_get("/app/", _page("app"))
    app.router.add_get("/admin/", _page("admin"))
    app.router.add_static("/app/", STATIC_DIR / "app")
    app.router.add_static("/admin/", STATIC_DIR / "admin")
    app.router.add_static("/common/", STATIC_DIR / "common")
    return app


def _page(name: str):
    async def handler(_: web.Request) -> web.FileResponse:
        return web.FileResponse(STATIC_DIR / name / "index.html")

    return handler


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    install_log_filter()

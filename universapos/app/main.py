"""UniversaPOS FastAPI application."""
import logging
import os
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from pathlib import Path

from . import cloud, pathcodes, phones
from .db import init_db, connect, get_setting
from .builder import BuilderError, purge_expired_archived_tables
from .routers.backup import rolling_daily_backup
from .routers import auth, catalog, people, sales, inventory, expenses, misc
from .routers import ai as ai_routes
from .routers import builder as builder_routes
from .routers import records as records_routes
from .routers import cfields as cfields_routes
from .routers import uploads as uploads_routes
from .routers import reports as reports_routes
from .routers import templates as templates_routes
from .routers import public as public_routes
from .routers import ext as ext_routes
from .routers import setup as setup_routes
from .routers import super as super_routes
from .routers import agents as agents_routes
from .routers import agentdist as agentdist_routes
from .routers import udhaar as udhaar_routes
from .routers import phones as phone_routes
from .routers import access as access_routes
from .routers import trade as trade_routes
from .routers import export as export_routes
from .routers import analytics as analytics_routes
from .routers import ledger as ledger_routes
from .routers import whatsapp as whatsapp_routes
from .services import udhaar

# no public API description pages: nobody needs a list of what the server can do
app = FastAPI(title="UniversaPOS", docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(GZipMiddleware, minimum_size=1500)
logger = logging.getLogger("universapos")

# ---------------------------------------------------------------------------
# Production HTTP security
# ---------------------------------------------------------------------------
MAX_BODY_BYTES = 25 * 1024 * 1024   # 25 MB covers 10 MB uploads with overhead
MAX_JSON_BYTES = 1024 * 1024        # ordinary requests are a few kilobytes
MAX_SIGN_IN_BYTES = 8 * 1024        # a username and a password
# the only routes that receive files
FILE_ROUTES = ("/api/uploads", "/api/setup/package", "/api/ledger/pages", "/api/records/", "/api/ai/transcribe")


def body_limit(path: str) -> int:
    if path.startswith(("/api/auth/", "/api/agent/login", "/api/agent/signup", "/v1/pairing/")):
        return MAX_SIGN_IN_BYTES
    return MAX_BODY_BYTES if path.startswith(FILE_ROUTES) else MAX_JSON_BYTES


class BodyTooLarge(Exception):
    pass

# The SPA is served same-origin; no external code origins are used.
# style-src allows inline styles (React inline style attributes).
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; "
       "frame-ancestors 'none'")


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # request body size guard (413 before the app ever parses it)
    limit = body_limit(request.url.path)
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        return JSONResponse(status_code=413,
                            content={"detail": "Request is too large."})
    # Content-Length is not a security boundary: clients may omit it or use
    # chunked transfer encoding. Count the actual streamed body as well.
    received = 0
    original_receive = request.receive

    async def limited_receive():
        nonlocal received
        message = await original_receive()
        received += len(message.get("body", b""))
        if received > limit:
            raise BodyTooLarge()
        return message

    request._receive = limited_receive
    if "pos_phone" in request.scope:
        path = request.url.path
        if path not in ("/v1/hub/hello", "/v1/pairing/claim") and not path.startswith("/app/"):
            if not path.startswith(phones.PHONE_PATHS):
                return JSONResponse(status_code=403, content={"detail": "Not available on a phone."})
            _, user = phones.device_for(request.scope["pos_phone"]) if request.scope["pos_phone"] else (None, None)
            if not user:
                return JSONResponse(status_code=401, content={
                    "detail": "This phone is not connected to the shop any more.", "code": "revoked"})
            request.scope["pos_phone_user"] = user
    # Requests made while the assistant is driving the screens may never touch
    # accounts, settings or backups, or destroy anything.
    if request.headers.get("x-agent-action") and request.method not in ("GET", "HEAD"):
        path = request.url.path
        if (path.startswith(("/api/users", "/api/settings", "/api/backups", "/api/setup", "/api/businesses", "/api/ai/team", "/api/ai/business",
                             "/api/ext", "/api/super", "/api/auth",
                             "/api/payment-methods", "/api/shifts", "/api/income", "/api/analytics", "/api/builder/apply", "/api/ledger", "/api/whatsapp"))
                or (path.startswith("/api/suppliers/") and path.rstrip("/").endswith("/payments"))
                or path.rstrip("/").rsplit("/", 1)[-1] in ("archive", "restore", "purge", "void", "return", "cancel")):
            return JSONResponse(status_code=403, content={
                "detail": "The assistant cannot do this. Please do it yourself."})
    # per-request correlation id (also returned to the client on 500s)
    request_id = secrets.token_hex(8)
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy",
                                "strict-origin-when-cross-origin")
    response.headers.setdefault("Content-Security-Policy", CSP)
    if request.url.scheme == "https":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    # don't cache authenticated API responses
    path = request.url.path
    if path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    elif path.startswith(("/assets/", "/media/")):
        # these file names carry their content: a browser may keep them for a year
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path == "/sw.js" or response.headers.get("content-type", "").startswith("text/html"):
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


@app.exception_handler(BodyTooLarge)
async def body_too_large_handler(request: Request, exc: BodyTooLarge):
    return JSONResponse(status_code=413,
                        content={"detail": "Request is too large."})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Never leak tracebacks or SQL errors to clients; log them privately."""
    request_id = getattr(request.state, "request_id", "?")
    logger.exception("Unhandled error [request %s] %s %s",
                     request_id, request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Something went wrong on our side. "
                           f"Reference: {request_id}"},
    )


# outermost, so every check below sees the real path
app.add_middleware(pathcodes.PathCodes, routes=lambda: app.openapi()["paths"].keys())


@app.on_event("startup")
def startup():
    init_db()
    # A message that was being sent when the app stopped may or may not have gone: never resend it by itself.
    conn = connect()
    try:
        conn.execute("UPDATE wa_messages SET status='unsure', error='The app closed while sending.' WHERE status IN ('sending','pending') AND attempts=0 OR status='sending'")
        conn.commit()
    finally:
        conn.close()
    # Retention job: permanently purge lists archived more than N days ago
    # (setting: archive_retention_days, default 30). One auto-backup is
    # taken before any purge batch.
    conn = connect()
    try:
        udhaar.backfill(conn)
        # A Shop PC has no platform admin to trigger it: one backup per day it is used.
        if os.environ.get("POS_LOCAL"):
            rolling_daily_backup(conn)
            cloud.start_sender()
            phones.init(conn)
            from . import web_dashboard
            if web_dashboard.enabled_businesses(conn):
                phones.start_relay()
            # Phones already paired expect the computer to be listening.
            if conn.execute("SELECT 1 FROM paired_devices WHERE revoked_at IS NULL").fetchone():
                try:
                    phones.start()
                except OSError:
                    logger.exception("The phone connection could not be opened")
        try:
            days = int(get_setting(conn, "archive_retention_days", "30") or 30)
        except ValueError:
            days = 30
        purge_expired_archived_tables(conn, days)
        conn.commit()
    finally:
        conn.close()


@app.exception_handler(BuilderError)
def builder_error_handler(request: Request, exc: BuilderError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.include_router(auth.router)
app.include_router(super_routes.router)
app.include_router(catalog.router)
app.include_router(udhaar_routes.router)
app.include_router(phone_routes.router)
app.include_router(access_routes.router)
app.include_router(trade_routes.router)
app.include_router(export_routes.router)
app.include_router(analytics_routes.router)
app.include_router(ledger_routes.router)
app.include_router(whatsapp_routes.router)
app.include_router(people.router)
app.include_router(sales.router)
app.include_router(inventory.router)
app.include_router(expenses.router)
app.include_router(expenses.users_router)
app.include_router(misc.router)
app.include_router(ai_routes.router)
app.include_router(builder_routes.router)
app.include_router(records_routes.router)
app.include_router(cfields_routes.router)
app.include_router(uploads_routes.router)
app.include_router(reports_routes.router)
app.include_router(templates_routes.router)
app.include_router(public_routes.router)
app.include_router(ext_routes.router)
app.include_router(setup_routes.router)
app.include_router(agents_routes.router)
app.include_router(agents_routes.super_router)
app.include_router(agentdist_routes.router)

# --------------------------------------------------------------------------
# Front-end (React SPA built with Vite into frontend/dist).
# `npm run dev` in frontend/ serves the app on :5173 and proxies /api here;
# in production the compiled bundle is served below, including the
# history-API fallback so client-side routes work on refresh.
# --------------------------------------------------------------------------
DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
ASSETS_DIR = DIST_DIR / "assets"

if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    """Serve the SPA shell; unknown paths fall back to index.html."""
    if full_path.startswith("api/"):
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    candidate = DIST_DIR / full_path
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST_DIR / "index.html")


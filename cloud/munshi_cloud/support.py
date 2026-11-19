"""Customer support requests from the public website.

Anyone may send one (no account), so the endpoint is the most exposed write in the product and is deliberately narrow: a fixed set of
fields, hard length limits, control characters removed, a hidden "website" field that real people never fill (filled = a bot: the
request is accepted silently and dropped), and rate limits per address and overall. Nothing the sender typed is ever used as markup,
SQL or a file name. Only Munshi operators can read the requests (the contact details are personal data), and every change to one is
written to the audit log.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import time

from aiohttp import web

from .api import LIMITER, STORE, USER, _error, _json_body, requires

SCHEMA = """
CREATE TABLE IF NOT EXISTS support_requests (
    id TEXT PRIMARY KEY, created_at REAL NOT NULL, name TEXT NOT NULL, contact TEXT NOT NULL,
    topic TEXT NOT NULL CHECK (topic IN ('question','problem','billing','other')), message TEXT NOT NULL, language TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','closed')), note TEXT, handled_by TEXT, updated_at REAL, source_hash TEXT);
CREATE INDEX IF NOT EXISTS support_requests_status ON support_requests(status, created_at);
"""
TOPICS = ("question", "problem", "billing", "other")
STATUSES = ("open", "in_progress", "closed")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")
MAX_NAME, MAX_CONTACT, MIN_MESSAGE, MAX_MESSAGE, MAX_NOTE = 80, 120, 10, 2000, 1000


def install(store) -> None:
    store.extend(SCHEMA)


def _clean(value, limit: int, multiline: bool = False) -> str:
    text = _CONTROL.sub("", str(value if value is not None else ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not multiline:
        text = " ".join(text.split())
    return text.strip()[:limit]


def _looks_like_contact(text: str) -> bool:
    digits = re.sub(r"\D", "", text)
    return bool(_EMAIL.match(text)) or (7 <= len(digits) <= 15 and len(text) <= 30)


def _source(request: web.Request) -> str:
    """A salted hash of the sender's address: enough to see one source sending many, not enough to identify anyone later."""
    return hashlib.sha256(f"support|{time.strftime('%Y-%m-%d')}|{request.remote}".encode()).hexdigest()[:16]


def _allowed_origin(request: web.Request) -> str | None:
    """The website may be hosted elsewhere (for example a static host). MUNSHI_SITE_ORIGINS lists the exact origins allowed to call
    this one endpoint from a browser; nothing else on the API is ever opened to other origins."""
    origin = request.headers.get("Origin", "")
    allowed = {o.strip().rstrip("/") for o in os.environ.get("MUNSHI_SITE_ORIGINS", "").split(",") if o.strip()}
    return origin if origin and origin in allowed else None


def _cors(request: web.Request, response: web.Response) -> web.Response:
    origin = _allowed_origin(request)
    if origin:
        response.headers.update({"Access-Control-Allow-Origin": origin, "Vary": "Origin"})
    return response


async def preflight(request: web.Request) -> web.Response:
    origin = _allowed_origin(request)
    if not origin:
        return web.Response(status=403)
    return web.Response(status=204, headers={"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type",
                                              "Access-Control-Max-Age": "600", "Vary": "Origin"})


async def submit(request: web.Request) -> web.Response:
    return _cors(request, await _submit(request))


async def _submit(request: web.Request) -> web.Response:
    limiter = request.app[LIMITER]
    if not await limiter.allow(f"support-try:{request.remote}", 40, 3600):        # attempts of any kind, so a typo-prone person is not locked out quickly
        return _error(429, "Too many attempts. Please try again later.")
    body = await _json_body(request)
    if str(body.get("website", "")).strip():                          # the hidden field: a person never sees it, so a bot filled it in
        return web.json_response({"ok": True, "reference": "SUP-" + secrets.token_hex(4).upper()}, status=201)
    name, contact = _clean(body.get("name"), MAX_NAME), _clean(body.get("contact"), MAX_CONTACT)
    message, topic = _clean(body.get("message"), MAX_MESSAGE, multiline=True), str(body.get("topic", "question"))
    language = "ur" if body.get("language") == "ur" else "en"
    if not name:
        return _error(400, "Please tell us your name.")
    if not _looks_like_contact(contact):
        return _error(400, "Please give an email address or a phone number we can reach you on.")
    if topic not in TOPICS:
        return _error(400, "Please choose a topic.")
    if len(message) < MIN_MESSAGE:
        return _error(400, "Please write a little more so we can help.")
    if not await limiter.allow(f"support:{request.remote}", 5, 3600) or not await limiter.allow("support:all", 300, 86400):      # messages actually stored
        return _error(429, "Too many messages. Please try again later.")
    reference = "SUP-" + secrets.token_hex(4).upper()
    with request.app[STORE]._tx() as c:
        c.execute("INSERT INTO support_requests (id, created_at, name, contact, topic, message, language, source_hash) VALUES (?,?,?,?,?,?,?,?)",
                  (reference, time.time(), name, contact, topic, message, language, _source(request)))
    return web.json_response({"ok": True, "reference": reference}, status=201)


@requires("staff", "admin")
async def list_requests(request: web.Request) -> web.Response:
    status = request.query.get("status", "")
    store = request.app[STORE]
    if status in STATUSES:
        rows = store._all("SELECT * FROM support_requests WHERE status = ? ORDER BY created_at DESC LIMIT 300", (status,))
    else:
        rows = store._all("SELECT * FROM support_requests ORDER BY CASE status WHEN 'closed' THEN 1 ELSE 0 END, created_at DESC LIMIT 300")
    counts = {r["status"]: r["n"] for r in store._all("SELECT status, COUNT(*) AS n FROM support_requests GROUP BY status")}
    return web.json_response({"items": [{k: r[k] for k in ("id", "created_at", "name", "contact", "topic", "message", "language", "status", "note", "handled_by", "updated_at")} for r in rows],
                              "counts": {s: counts.get(s, 0) for s in STATUSES}})


@requires("staff", "admin")
async def update_request(request: web.Request) -> web.Response:
    body, store = await _json_body(request), request.app[STORE]
    status, note = body.get("status"), body.get("note")
    if status is not None and status not in STATUSES:
        return _error(400, "Unknown status.")
    if status is None and note is None:
        return _error(400, "Nothing to change.")
    request_id = request.match_info["request_id"]
    row = store._one("SELECT * FROM support_requests WHERE id = ?", (request_id,))
    if row is None:
        return _error(404, "Request not found.")
    changes = {"updated_at": time.time(), "handled_by": request[USER]["username"]}
    if status is not None:
        changes["status"] = status
    if note is not None:
        changes["note"] = _clean(note, MAX_NOTE, multiline=True) or None
    with store._tx() as c:
        c.execute(f"UPDATE support_requests SET {', '.join(f'{k} = ?' for k in changes)} WHERE id = ?", [*changes.values(), request_id])
    store.audit("support.update", {"id": request_id, "status": changes.get("status"), "note_changed": "note" in changes}, actor_id=request[USER]["id"])
    return web.json_response({"ok": True})


def add_support_routes(app: web.Application) -> None:
    install(app[STORE])
    r = app.router
    r.add_post("/api/support", submit)
    r.add_route("OPTIONS", "/api/support", preflight)
    r.add_get("/api/admin/support", list_requests)
    r.add_post("/api/admin/support/{request_id}", update_request)

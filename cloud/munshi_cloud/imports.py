"""Bringing records in: CSV import and bill/khata photo scanning. Both only create drafts or staged rows; the owner approves."""

from __future__ import annotations

import base64
import time
import uuid

from aiohttp import web

from . import prompts
from .api import ASSISTANT, SHOP, STORE, TELEMETRY, TENANT_ROLES, USER, _json_body
from .llm import LLMError, LLMNotConfigured, LLMRejected, LLMUnavailable, Trace
from .shopapi import OWNER, WRITERS, Abort, _audit, _shop, endpoint
from .shopdata import UnreadableImport
from .telemetry import new_request_id, session_ref

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_SCAN_ROWS = 30
SCAN_KINDS = ["sale", "payment_received", "purchase", "payment_made", "expense"]

SCAN_SCHEMA = {
    "type": "object",
    "properties": {
        "page": {"type": "string"},
        "rows": {"type": "array", "items": {"type": "object", "properties": {
            "party": {"type": "string"}, "detail": {"type": "string"}, "amount": {"type": "number"}, "kind": {"type": "string", "enum": SCAN_KINDS},
            "on_credit": {"type": "boolean"}, "confidence": {"type": "number"}},
            "required": ["party", "detail", "amount", "kind", "on_credit", "confidence"], "additionalProperties": False}},
    },
    "required": ["page", "rows"],
    "additionalProperties": False,
}


def image_type(data: bytes) -> str | None:
    """Sniff the real format from the first bytes; the client's claimed type is never trusted."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def read_upload(request: web.Request, names: tuple[str, ...], limit: int) -> tuple[str, bytes]:
    try:
        reader = await request.multipart()
        async for part in reader:
            if part.name in names:
                data = bytearray()
                while chunk := await part.read_chunk(64 * 1024):
                    data.extend(chunk)
                    if len(data) > limit:
                        raise Abort(413, f"That file is too large (the limit is {limit // (1024 * 1024)} MB).")
                return part.filename or "upload", bytes(data)
    except (ValueError, AssertionError):
        raise Abort(400, "Send the file as multipart form data.")
    raise Abort(400, "No file was sent.")


@endpoint(*WRITERS)
async def import_preview(request: web.Request) -> web.Response:
    name, content = await read_upload(request, ("file",), MAX_CSV_BYTES)
    if name.lower().endswith((".xlsx", ".xls", ".xlsm")):
        raise Abort(415, "Excel files cannot be read directly. In Excel use File, Save As, CSV, then choose that file.")
    try:
        staged = request.app[SHOP].stage_import(request[USER]["tenant_id"], request[USER]["id"], name, content)
    except UnreadableImport as exc:
        raise Abort(422, str(exc))
    return web.json_response(staged)


@endpoint(*WRITERS)
async def import_commit(request: web.Request) -> web.Response:
    body = await _json_body(request)
    done = request.app[SHOP].commit_import(request[USER]["tenant_id"], body.get("id") if isinstance(body.get("id"), str) else None, request[USER]["id"])
    if done is None:
        raise Abort(404, "There is nothing waiting to be imported. Choose the file again.")
    _audit(request, "import.commit", {"created": done["created"], "file": done["file"]})
    return web.json_response({"ok": True, "created": done["created"]})


@endpoint(*WRITERS)
async def scan_page(request: web.Request) -> web.Response:
    """Read a photo of a khata page or bill into draft entries. Nothing is saved until the owner confirms the lines."""
    assistant, shop, user = request.app[ASSISTANT], request.app[SHOP], request[USER]
    if not assistant.primary.enabled:
        raise Abort(501, "Reading a photo needs the AI assistant, which is not set up yet.")
    _, data = await read_upload(request, ("file", "image"), MAX_IMAGE_BYTES)
    mime = image_type(data)
    if mime is None:
        raise Abort(415, "That does not look like a photo. Use a JPEG, PNG or WebP picture.")
    request_id, trace, started = new_request_id(), Trace(), time.perf_counter()
    status, error = "ok", None
    vision = assistant.primary.for_component("vision")
    message = {"role": "user", "content": [{"type": "text", "text": "Transcribe the transaction lines on this page."},
                                           {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}]}
    try:
        result = await vision.complete([message], system=prompts.load("scan"), json_schema=SCAN_SCHEMA, schema_name="scan", max_tokens=2000, temperature=0.0, trace=trace)
        page = result.json()
    except LLMNotConfigured:
        status = "error"
        raise Abort(501, "Reading a photo needs the AI assistant, which is not set up yet.")
    except LLMUnavailable as exc:
        status, error = "error", str(exc)
        raise Abort(503, "The assistant is busy. Please try again shortly.")
    except (LLMRejected, LLMError) as exc:
        status, error = "error", str(exc)
        raise Abort(422, "I could not read that photo. Try again with the whole page in good light.")
    finally:
        request.app[TELEMETRY].record(request_id, trace, tenant_id=user["tenant_id"], user_id=user["id"], session_ref=session_ref(request.headers.get("Authorization", "")[7:]),
                                      channel="scan", query="[photo]", status=status, error=error, total_ms=int((time.perf_counter() - started) * 1000))
    batch, rows = f"scan_{uuid.uuid4().hex[:12]}", []
    for line in page.get("rows", [])[:MAX_SCAN_ROWS]:
        amount = line.get("amount")
        if not isinstance(amount, (int, float)) or amount <= 0 or not (line.get("party") or line.get("detail")):
            continue
        confidence = max(0.0, min(1.0, float(line.get("confidence") or 0)))
        draft = shop.create_draft(tenant_id=user["tenant_id"], shop_id=_shop(request)["id"], user_id=user["id"], kind=line["kind"], party=line.get("party", ""), lines=[],
                                  amount=float(amount), on_credit=bool(line.get("on_credit")), note=line.get("detail", ""), source="scan", heard="", confidence=confidence, request_id=batch)
        rows.append({"id": draft["id"], "party": draft["party"], "detail": draft["note"], "amount": draft["total"], "confidence": confidence})
    if not rows:
        raise Abort(422, "I could not find any lines with an amount on that page.")
    return web.json_response({"draft_id": batch, "page": str(page.get("page", ""))[:120] or "Scanned page", "rows": rows})


@endpoint(*TENANT_ROLES)
async def pos_discovery_permission(request: web.Request) -> web.Response:
    """Owner gate for connecting a discovered POS; local steps require separate consent."""
    return web.json_response(request.app[STORE].pos_discovery_permission(request[USER]["tenant_id"]))


@endpoint(*OWNER)
async def set_pos_discovery_permission(request: web.Request) -> web.Response:
    """Owner-controlled consent for schema-only POS discovery."""
    body = await _json_body(request)
    if type(body.get("allow")) is not bool:
        raise Abort(400, "Choose allow or revoke explicitly.")
    allow = body["allow"]
    note = body.get("note") if isinstance(body.get("note"), str) else ""
    store, user = request.app[STORE], request[USER]
    if allow:
        permission = store.grant_pos_discovery(user["tenant_id"], user["id"], note)
        _audit(request, "pos_discovery.grant", {"scope": permission["scope"]})
    else:
        permission = store.revoke_pos_discovery(user["tenant_id"], user["id"])
        _audit(request, "pos_discovery.revoke", {"scope": permission["scope"]})
        from .api import HUB
        await request.app[HUB].revoke_discovery(user["tenant_id"])
    return web.json_response({"ok": True, **permission})


def add_import_routes(app: web.Application) -> None:
    r = app.router
    r.add_post("/api/import/preview", import_preview)
    r.add_post("/api/import/commit", import_commit)
    r.add_post("/api/scan", scan_page)
    r.add_get("/api/pos-discovery/permission", pos_discovery_permission)
    r.add_post("/api/pos-discovery/permission", set_pos_discovery_permission)

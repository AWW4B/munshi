"""Khata scan: photos of ledger pages read into an editable table, on the shop computer.

Shop computer (the desktop window and paired phones use the same routes, with the shop's sign-in):

    POST /api/khata/pages                     one photo (multipart `file`, up to 15 MB): queued, read one at a time in the background
    GET  /api/khata/pages                     every page and how far it has got (and whether the reader is installed)
    GET  /api/khata/pages/{id}[?image=1]      one page with its table (and, on request, the cleaned picture as a data: URL)
    POST /api/khata/pages/{id}/delete         forget a page
    POST /api/khata/pages/{id}/cloud          read the page again with Munshi AI (only for shops the admin approved)
    POST /api/khata/fix                       the owner says what is wrong; the model proposes cell changes to keep or undo
    POST /api/khata/transcribe                a spoken correction (multipart `audio`) -> its words
    POST /api/khata/save                      the table as a new Records table, or added to an existing one

Cloud (agent token, like the AI proxy):

    POST /api/agent/khata/read                one small JPEG of a page -> the table as JSON; the picture is never stored

The reader is Tesseract with Urdu and English models (see ocr/); nothing leaves the computer unless the owner asks for Munshi AI.
"""

from __future__ import annotations

import logging
import os
import time

import aiohttp
from aiohttp import web

from .api import ASSISTANT, LIMITER, USER, _error, _json_body, requires
from .ocr import edits as khata_edits
from .ocr.engine import OcrUnavailable, TesseractEngine
from .ocr.pages import MAX_UPLOAD, PageStore
from .ocr.preprocess import ImageError

log = logging.getLogger("munshi.khata")

KHATA = web.AppKey("khata_pages", PageStore)
WRITERS = ("owner", "accountant", "salesman")
DESIGNERS = ("owner", "accountant")
MAX_ROWS_SAVED = 2000
MAX_COLUMNS = 30
TYPE_TO_RECORD = {"text": "text", "number": "number", "amount": "money", "date": "date"}
CLOUD_TIMEOUT = 150


def make_engine():
    """The reader for this computer. Tests replace this function with one that returns a fake."""
    return TesseractEngine()


def _store(request: web.Request) -> PageStore:
    return request.app[KHATA]


def _engine_info(store: PageStore) -> dict:
    try:
        engine = store._engine_for()
    except OcrUnavailable as exc:
        return {"available": False, "urdu": False, "message": str(exc)}
    return {"available": True, "urdu": bool(getattr(engine, "has_urdu", True)), "message": ""}


# ------------------------------------------------------------------ pages
@requires(*WRITERS)
async def upload_page(request: web.Request) -> web.Response:
    user = request[USER]
    if not await request.app[LIMITER].allow(f"khata-upload:{user['id']}", 60, 60):
        return _error(429, "Too many photos at once. Wait a minute.")
    if (request.content_length or 0) > MAX_UPLOAD + 65536:
        return _error(413, "That photo is too large (the limit is 15 MB).")
    try:
        reader = await request.multipart()
        field = await reader.next()
        while field is not None and field.name not in ("file", "image"):
            field = await reader.next()
    except (AssertionError, ValueError, KeyError):
        return _error(400, "Send the photo as multipart form data.")
    if field is None:
        return _error(400, "Send the photo in a field called file.")
    name, data = field.filename or "page", bytearray()
    while True:
        chunk = await field.read_chunk(256 * 1024)
        if not chunk:
            break
        data += chunk
        if len(data) > MAX_UPLOAD:
            return _error(413, "That photo is too large (the limit is 15 MB).")
    try:
        page = _store(request).submit(bytes(data), name, user["username"])
    except ImageError as exc:
        return _error(400, str(exc))
    except ValueError as exc:
        return _error(429, str(exc))
    return web.json_response({"page": page.public()}, status=201)


@requires(*WRITERS)
async def list_pages(request: web.Request) -> web.Response:
    store = _store(request)
    return web.json_response({"pages": store.listing(), "ocr": _engine_info(store)})


@requires(*WRITERS)
async def get_page(request: web.Request) -> web.Response:
    page = _store(request).get(request.match_info["page_id"])
    if page is None:
        return _error(404, "That page is gone (pages are kept for a few hours). Upload the photo again.")
    out = page.public(with_result=True)
    if request.query.get("image") == "1" and page.preview:
        import base64

        out["image"] = "data:image/jpeg;base64," + base64.b64encode(page.preview).decode("ascii")
    return web.json_response(out)


@requires(*WRITERS)
async def delete_page(request: web.Request) -> web.Response:
    _store(request).delete(request.match_info["page_id"])
    return web.json_response({"ok": True})


# ------------------------------------------------------------------ Munshi AI reading of one page
def _cloud_link() -> tuple[str, str, str]:
    return (os.environ.get("MUNSHI_CLOUD_URL", "").rstrip("/"), os.environ.get("MUNSHI_CLOUD_AGENT_ID", ""), os.environ.get("MUNSHI_CLOUD_AGENT_TOKEN", ""))


@requires(*WRITERS)
async def read_with_ai(request: web.Request) -> web.Response:
    from .ocr import vision

    store = _store(request)
    page = store.get(request.match_info["page_id"])
    if page is None or not page.preview:
        return _error(404, "That page is not ready. Wait until it has been read, or upload the photo again.")
    base, agent_id, token = _cloud_link()
    if not (base and agent_id and token):
        return _error(409, "This shop computer is not linked to a Munshi account yet, so Munshi AI is not available. Reading with the built-in reader still works.")
    if not await request.app[LIMITER].allow(f"khata-ai:{request[USER]['id']}", 20, 3600):
        return _error(429, "Too many pages sent to Munshi AI. Wait a while.")
    form = aiohttp.FormData()
    form.add_field("image", vision.shrink(page.preview), filename="page.jpg", content_type="image/jpeg")
    headers = {"Authorization": f"Bearer {token}", "X-Munshi-Agent": agent_id}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=CLOUD_TIMEOUT)) as session:
            async with session.post(base + "/api/agent/khata/read", data=form, headers=headers) as resp:
                body = await resp.json(content_type=None) if resp.content_type.endswith("json") else {}
                status = resp.status
    except (aiohttp.ClientError, TimeoutError, ValueError):
        return _error(503, "Munshi AI could not be reached. Check the internet connection and try again.")
    if status == 200:
        result = vision.to_result(body.get("table") or {}, tuple((page.result or {}).get("size") or (0, 0)))
        if result["status"] != "table":
            return _error(502, "Munshi AI could not find a table on this page either. You can build the table by hand from the lines.")
        store.replace_result(page.id, result, "munshi-ai")
        return web.json_response(page.public(with_result=True))
    message = body.get("error") if isinstance(body, dict) else None
    friendly = {401: "This shop computer's link to Munshi is not valid. Link it again from Settings.",
                402: "This month's AI allowance is used up. It renews on the 1st.",
                403: message or "Munshi AI is not approved for this shop yet. Ask for AI access first. Reading with the built-in reader and editing by hand still work.",
                429: "Too many pages sent to Munshi AI. Wait a minute."}
    return _error(502 if status >= 500 else status if status in friendly else 502, friendly.get(status, "Munshi AI could not read this page."))


# ------------------------------------------------------------------ correction by words
@requires(*WRITERS)
async def fix_table(request: web.Request) -> web.Response:
    from .llm import LLMError, LLMNotConfigured, LLMRejected, LLMUnavailable

    body = await _json_body(request) if (request.content_length or 0) <= 64 * 1024 else await _big_json(request)
    instruction = str(body.get("instruction") or "").strip()[:khata_edits.MAX_INSTRUCTION]
    columns, rows = body.get("columns"), body.get("rows")
    if not instruction:
        return _error(400, "Say what is wrong with the table.")
    if not isinstance(columns, list) or not isinstance(rows, list) or not 1 <= len(columns) <= MAX_COLUMNS or len(rows) > MAX_ROWS_SAVED:
        return _error(400, "Send the table's columns and rows.")
    table = {"columns": [c for c in columns if isinstance(c, dict)], "rows": [r for r in rows if isinstance(r, dict)]}
    assistant = request.app.get(ASSISTANT)
    llm = assistant.primary if assistant is not None else None
    if llm is None or not llm.enabled:
        return _error(503, "Munshi AI is not set up on this computer. Fix the cells by hand.")
    if not await request.app[LIMITER].allow(f"khata-fix:{request[USER]['id']}", 30, 60):
        return _error(429, "Too many requests. Wait a minute.")
    message = {"role": "user", "content": f"{khata_edits.compact(table)}\n\nThe owner says: {instruction}"}
    try:
        result = await llm.for_component("khata_fix").complete([message], system=khata_edits.SYSTEM, json_schema=khata_edits.SCHEMA,
                                                              schema_name="khata_edits", max_tokens=900, temperature=0)
        data = result.json()
    except LLMNotConfigured:
        return _error(503, "Munshi AI is not set up on this computer. Fix the cells by hand.")
    except LLMRejected:
        return _error(403, "Munshi AI is not available for this shop yet. Ask for AI access on the Ask page. You can still fix the cells by hand.")
    except LLMUnavailable:
        return _error(503, "Munshi AI is busy. Try again in a moment, or fix the cells by hand.")
    except LLMError:
        return _error(502, "Munshi AI did not give an answer that could be used. Say it another way, or fix the cells by hand.")
    changes = khata_edits.clean_edits(data.get("edits"), table)
    question = str(data.get("question") or "").strip()[:300]
    note = str(data.get("note") or "").strip()[:300]
    return web.json_response({"edits": changes, "question": question if not changes else "", "note": note})


async def _big_json(request: web.Request) -> dict:
    """A table with many rows is bigger than the usual 64 KB limit for JSON (up to 1 MB here)."""
    import json

    if (request.content_length or 0) > 1024 * 1024:
        raise web.HTTPRequestEntityTooLarge(max_size=1024 * 1024, actual_size=request.content_length, text='{"error": "That table is too large."}', content_type="application/json")
    try:
        body = json.loads(await request.read() or b"{}")
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text='{"error": "Body must be a JSON object."}', content_type="application/json")
    return body


@requires(*WRITERS)
async def transcribe(request: web.Request) -> web.Response:
    """A spoken correction: multipart `audio` (up to 10 MB) and optional `language`; the words come back, nothing is stored."""
    from .api import SPEECH, _looks_like_audio
    from .speech import SpeechError, SpeechNotConfigured

    speech = request.app[SPEECH]
    if not speech.can_transcribe:
        return _error(501, "Speech to text is not set up. Type the correction instead.")
    if not await request.app[LIMITER].allow(f"khata-voice:{request[USER]['id']}", 30, 60):
        return _error(429, "Too many recordings. Wait a minute.")
    audio, content_type, language = None, "audio/webm", None
    try:
        reader = await request.multipart()
        async for part in reader:
            if part.name == "audio":
                content_type = part.headers.get("Content-Type", "") or content_type
                audio = bytes(await part.read(decode=False))
            elif part.name == "language":
                language = (await part.text())[:8]
    except (ValueError, AssertionError):
        return _error(400, "Send the recording as multipart form data.")
    if not audio or len(audio) > 10 * 1024 * 1024 or not _looks_like_audio(audio):
        return _error(415, "That does not look like an audio recording.")
    try:
        heard = await speech.transcribe(audio, content_type, language if language in ("ur", "en") else None,
                                        keyterms=["row", "amount", "naam", "raqam", "pehli", "doosri", "teesri", "chauthi"])
    except SpeechNotConfigured:
        return _error(501, "Speech to text is not set up. Type the correction instead.")
    except SpeechError:
        return _error(502, "The recording could not be understood. Try again or type it.")
    return web.json_response({"text": heard.text.strip()[:600], "confidence": heard.confidence})


# ------------------------------------------------------------------ saving
def _labels(columns: list[dict]) -> list[str]:
    """One label per column: the heading, or 'Column n'; duplicates get a number, so the Records table accepts them."""
    out, taken = [], set()
    for i, c in enumerate(columns, 1):
        label = str(c.get("name") or "").strip()[:60] or f"Column {i}"
        base, n = label, 2
        while label.lower() in taken:
            label, n = f"{base} {n}", n + 1
        taken.add(label.lower())
        out.append(label)
    return out


def _save_handler():
    from munshi_agent.localdb.custom import CustomTableError, coerce

    from .records import _public_table, route

    @route(*WRITERS)
    async def save(request, tables, records):
        body = await _big_json(request)
        columns, rows = body.get("columns"), body.get("rows")
        if not isinstance(columns, list) or not isinstance(rows, list) or not 1 <= len(columns) <= MAX_COLUMNS or not 1 <= len(rows) <= MAX_ROWS_SAVED:
            return _error(400, "Send the table's columns and some rows.")
        columns = [c for c in columns if isinstance(c, dict)]
        skipped = sum(1 for r in rows if isinstance(r, dict) and r.get("excluded"))
        keep = []                                                     # crossed-out rows and empty rows are not saved
        for r in rows:
            if not isinstance(r, dict) or r.get("excluded"):
                continue
            cells = [str(c.get("text", "") if isinstance(c, dict) else c or "").strip() for c in (r.get("cells") or [])][:len(columns)]
            cells += [""] * (len(columns) - len(cells))
            if any(cells):
                keep.append(cells)
        if not keep:
            return _error(400, "There are no rows to save. Include at least one row.")
        target = str(body.get("table_id") or "")
        if target:                                                    # added to a table the shop already has
            table = tables.get_table(target)
            mapping = body.get("map")
            if not isinstance(mapping, list) or len(mapping) != len(columns):
                return _error(400, "Say which column of the table each column goes to.")
            wanted = {c["id"]: c for c in table["columns"]}
            targets = [wanted.get(str(m)) if m else None for m in mapping]
            used = [t["id"] for t in targets if t]
            if not used or len(set(used)) != len(used):
                return _error(400, "Choose a different column of the table for each column you keep.")
        else:
            if request[USER]["role"] not in DESIGNERS:
                return _error(403, "Only the owner or accountant can make a new table. Ask them, or add to an existing table.")
            title = str(body.get("title") or "").strip()[:80]
            if not title:
                return _error(400, "Give the new table a name.")
            labels = _labels(columns)
            types = [TYPE_TO_RECORD.get(c.get("type"), "text") for c in columns]
            for i, kind in enumerate(types):                          # a date or number column that holds something else becomes text: no value is lost
                if kind != "text" and not _all_fit(kind, [cells[i] for cells in keep]):
                    types[i] = "text"
            targets = [{"label": labels[i], "type": types[i], "required": False, "choices": []} for i in range(len(columns))]
        problems = []
        for cells in keep:                                            # '12/11/26' and 'Rs 1,500/-' are written the way the table stores them
            for i, text in enumerate(cells):
                if targets[i] is not None:
                    cells[i] = _norm(targets[i]["type"], text)
        for n, cells in enumerate(keep, 1):
            for i, text in enumerate(cells):
                if targets[i] is None:
                    continue
                try:
                    coerce(targets[i], text)
                except CustomTableError as exc:
                    problems.append({"row": n, "column": i + 1, "message": str(exc)})
        if problems:
            first = " ".join(f"Row {p['row']}, column {p['column']}: {p['message']}" for p in problems[:3])
            return web.json_response({"error": f"Some values do not fit their columns. {first}", "problems": problems[:40]}, status=400)
        if not target:
            table = tables.create_table(title, [{"label": t["label"], "type": t["type"]} for t in targets], "Read from a photo of a khata page")
            targets = list(table["columns"])
        for cells in keep:
            tables.insert(table["id"], {t["id"]: cells[i] for i, t in enumerate(targets) if t is not None})
        table = tables.get_table(table["id"])
        table["row_count"] = len(keep)
        return web.json_response({"table": _public_table(table), "saved": len(keep), "skipped": skipped, "created": not target}, status=201)

    return save


def _norm(kind: str, text: str) -> str:
    from .ocr.digits import clean_amount_text, normalise_digits, parse_amount, parse_date

    if kind in ("number", "money", "integer") and text and parse_amount(text) is not None:
        return clean_amount_text(text)
    if kind == "date" and text:
        return parse_date(text) or normalise_digits(text)
    return text


def _all_fit(kind: str, values: list) -> bool:
    import datetime

    for v in values:
        text = _norm(kind, str(v or "").strip())
        if not text:
            continue
        if kind == "date":
            try:
                datetime.date.fromisoformat(text[:10])
            except ValueError:
                return False
        elif kind in ("number", "money"):
            try:
                float(text)
            except ValueError:
                return False
    return True


# ------------------------------------------------------------------ cloud: the optional AI reading
async def cloud_read(request: web.Request) -> web.Response:
    from . import entitlements
    from .agentproxy import AGENT_LLM, _authenticate, _record, agent_calls_this_month
    from .api import STORE
    from .llm import LLMNotConfigured, LLMRejected, LLMUnavailable
    from .ocr import vision

    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    app, store = request.app, request.app[STORE]
    if not await app[LIMITER].allow(f"agent-khata:{agent['id']}", 6, 60):
        return _error(429, "Too many pages at once. Wait a minute.")
    if not entitlements.allowed(store, "ask", agent["tenant_id"], agent["shop_id"]):
        return entitlements.deny_response("ask")
    tenant = store.get_tenant(agent["tenant_id"]) or {}
    allowance = int(tenant.get("monthly_query_quota") or 0)
    used = agent_calls_this_month(app, agent["tenant_id"]) + store.queries_this_month(agent["tenant_id"])
    if used >= allowance:
        return _error(402, "This month's AI allowance for your plan is used up. It renews on the 1st.")
    if (request.content_length or 0) > 2 * 1024 * 1024:
        return _error(413, "The picture is too large (the limit is 1.5 MB).")
    try:
        reader = await request.multipart()
        field = await reader.next()
        while field is not None and field.name != "image":
            field = await reader.next()
        data = bytearray()
        while field is not None:
            chunk = await field.read_chunk(256 * 1024)
            if not chunk:
                break
            data += chunk
            if len(data) > vision.MAX_IMAGE_BYTES + 64 * 1024:
                return _error(413, "The picture is too large (the limit is 1.5 MB).")
    except (AssertionError, ValueError, KeyError):
        return _error(400, "Send the picture as multipart form data in a field called image.")
    if not data or not (bytes(data[:3]) == b"\xff\xd8\xff" or bytes(data[:4]) == b"\x89PNG"):
        return _error(400, "Send a JPEG or PNG picture.")
    started = time.monotonic()
    try:
        result = await app[AGENT_LLM].complete([vision.image_message(bytes(data))], system=vision.SYSTEM, json_schema=vision.SCHEMA,
                                               schema_name="khata_page", max_tokens=3500, temperature=0)
        table = result.json()
    except LLMNotConfigured:
        _record(app, agent, status="error", error="not_configured", started=started)
        return _error(503, "AI is not configured on the Munshi server yet.")
    except LLMUnavailable:
        _record(app, agent, status="error", error="unavailable", started=started)
        return _error(503, "The AI service is busy. Try again in a moment.")
    except Exception as exc:  # noqa: BLE001 - a rejected request or a reply that is not the table
        log.warning("khata read failed: %s", type(exc).__name__)
        _record(app, agent, status="error", error="rejected" if isinstance(exc, LLMRejected) else "bad_reply", started=started)
        return _error(502, "The AI service could not read that page.")
    _record(app, agent, status="ok", result=result, started=started)          # numbers only: the picture and the table are not kept
    return web.json_response({"table": table, "model": result.model, "usage": {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens},
                              "allowance": {"used": used + 1, "limit": allowance}})


# ------------------------------------------------------------------ wiring
def add_khata_routes(app: web.Application) -> None:
    store = PageStore(lambda: make_engine())
    app[KHATA] = store

    async def _stop(_app: web.Application) -> None:
        store.close()

    app.on_cleanup.append(_stop)
    r = app.router
    r.add_post("/api/khata/pages", upload_page)
    r.add_get("/api/khata/pages", list_pages)
    r.add_get("/api/khata/pages/{page_id}", get_page)
    r.add_post("/api/khata/pages/{page_id}/delete", delete_page)
    r.add_post("/api/khata/pages/{page_id}/cloud", read_with_ai)
    r.add_post("/api/khata/fix", fix_table)
    r.add_post("/api/khata/transcribe", transcribe)
    r.add_post("/api/khata/save", _save_handler())


def add_khata_cloud_routes(app: web.Application) -> None:
    """Cloud side: an optional AI reading of a hard page for approved shops (agent-token auth)."""
    app.router.add_post("/api/agent/khata/read", cloud_read)

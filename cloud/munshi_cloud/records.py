"""The shop's own records: tables the owner designs inside the Munshi app (docs/RECORDS.md).

Where they live: in the shop's own encrypted database on the shop computer (agent/munshi_agent/localdb), opened by the shop server that
Munshi Desktop runs. The desktop window and every paired phone reach them through these routes, with the same sign-in and roles as the
rest of the shop app. Munshi's online service never holds them; a deployment without a shop database answers 501 ("available on Munshi
Desktop") and the app says so.

Who may do what:
  read tables and rows                     everyone in the shop
  add and edit rows                        owner, accountant, salesman
  design tables, import, delete rows       owner, accountant
  archive or delete a table, backups       owner

Names typed by people (tables, columns, choices) are labels only: they never become SQL identifiers (see custom.py).
"""

from __future__ import annotations

import csv
import io
import json
import re
import tempfile
from pathlib import Path

from aiohttp import web

from .permissions import roles_for
from .api import ASSISTANT, SHOP, TENANT_ROLES, USER, _error, _json_body, requires

RECORDS = web.AppKey("records", object)
WRITERS = ("owner", "accountant", "salesman")
DESIGNERS = ("owner", "accountant")
OWNER = ("owner",)
MAX_CSV = 5 * 1024 * 1024
UNAVAILABLE = "Your own tables live on the shop computer. Open Munshi on the shop computer (Munshi Desktop) to use them."


class ShopRecords:
    """The shop database, opened once by the shop server."""

    def __init__(self, db, directory: Path):
        from munshi_agent.localdb.custom import CustomTables, CustomTableError, TYPES

        self.db, self.directory = db, Path(directory)
        self._tables_cls, self.Error, self.TYPES = CustomTables, CustomTableError, TYPES

    def tables(self, user: dict):
        return self._tables_cls(self.db, actor=user["username"])

    def close(self) -> None:
        self.db.checkpoint_and_close()


def open_shop_records(directory: Path, allow_plaintext: bool) -> tuple[ShopRecords | None, str | None, str]:
    """(records, recovery key shown once, problem). Never raises: a missing encryption component disables the feature, not the server."""
    try:
        from munshi_agent.localdb.db import ShopDatabase
    except ImportError:
        return None, None, "The shop database component is not installed."
    try:
        db, recovery = ShopDatabase.open_with_keyfile(directory, allow_plaintext=allow_plaintext)
    except Exception as exc:  # noqa: BLE001 - shown to the owner on the desktop, never a path or a traceback
        return None, None, f"The shop database could not be opened ({type(exc).__name__})."
    return ShopRecords(db, directory), recovery, ""


# ------------------------------------------------------------------ plumbing
def _records(request: web.Request) -> ShopRecords | None:
    return request.app.get(RECORDS)


def route(*roles):
    """Role check, 501 without a shop database, and clean 400s for anything the table layer refuses."""
    def decorator(handler):
        @requires(*roles)
        async def wrapper(request: web.Request):
            records = _records(request)
            if records is None:
                return _error(501, UNAVAILABLE)
            try:
                return await handler(request, records.tables(request[USER]), records)
            except records.Error as exc:
                return _error(400, str(exc))
        wrapper.__name__ = handler.__name__
        wrapper.required_roles = roles
        return wrapper
    return decorator


def _public_table(table: dict) -> dict:
    """What the app sees: labels and types, never the generated physical names."""
    return {"id": table["id"], "label": table["label"], "description": table.get("description") or "", "created_at": table["created_at"],
            "archived": bool(table.get("archived_at")), "row_count": table.get("row_count"),
            "columns": [{"id": c["id"], "label": c["label"], "type": c["type"], "required": c["required"], "choices": c["choices"], "unit": c["unit"]}
                        for c in table["columns"]]}


async def _file_body(request: web.Request) -> dict:
    """A JSON body that carries a CSV file (up to 5 MB), larger than the usual 64 KB limit for JSON."""
    if (request.content_length or 0) > MAX_CSV + 65536:
        raise web.HTTPRequestEntityTooLarge(max_size=MAX_CSV, actual_size=request.content_length,
                                            text=json.dumps({"error": "That file is too large (the limit is 5 MB)."}), content_type="application/json")
    try:
        body = json.loads(await request.read() or b"{}")
    except (ValueError, UnicodeDecodeError):
        body = None
    if not isinstance(body, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "Body must be a JSON object."}), content_type="application/json")
    return body


# ------------------------------------------------------------------ tables
@route(*TENANT_ROLES)
async def list_tables(request, tables, records):
    archived = request.query.get("archived") == "1"
    return web.json_response({"tables": [_public_table(t) for t in tables.list_tables(include_archived=archived)],
                              "encryption": records.db.encryption, "types": list(records.TYPES)})


@route(*DESIGNERS)
async def create_table(request, tables, records):
    body = await _json_body(request)
    table = tables.create_table(body.get("label", ""), body.get("columns"), body.get("description", ""))
    return web.json_response(_public_table(table), status=201)


@route(*TENANT_ROLES)
async def get_table(request, tables, records):
    table = tables.get_table(request.match_info["table_id"])
    table["row_count"] = records.db.one(f"SELECT COUNT(*) AS n FROM {table['physical']}")["n"]
    return web.json_response(_public_table(table))


@route(*DESIGNERS)
async def change_table(request, tables, records):
    """One endpoint for the structural changes the app offers: {action: add_column | rename | rename_column | hide_column | describe}."""
    table_id, body = request.match_info["table_id"], await _json_body(request)
    action = body.get("action")
    if action == "add_column":
        table = tables.add_column(table_id, body.get("column") or {})
    elif action == "rename":
        table = tables.rename_table(table_id, body.get("label", ""))
    elif action == "rename_column":
        table = tables.rename_column(table_id, str(body.get("column_id", "")), body.get("label", ""))
    elif action == "hide_column":
        table = tables.archive_column(table_id, str(body.get("column_id", "")))
    elif action == "describe":
        tables.get_table(table_id)
        with records.db.tx() as c:
            c.execute("UPDATE custom_tables SET description = ? WHERE id = ?", (str(body.get("description", ""))[:500], table_id))
        table = tables.get_table(table_id)
    else:
        return _error(400, "Unknown change.")
    return web.json_response(_public_table(table))


@route(*OWNER)
async def archive_table(request, tables, records):
    tables.archive_table(request.match_info["table_id"])
    return web.json_response({"ok": True})


@route(*OWNER)
async def restore_table(request, tables, records):
    return web.json_response(_public_table(tables.restore_table(request.match_info["table_id"])))


@route(*OWNER)
async def delete_table(request, tables, records):
    """Destructive, so it needs both the owner's PIN and the table's name typed back."""
    body = await _json_body(request)
    verdict = request.app[SHOP].check_pin(request[USER]["id"], str(body.get("pin") or ""))
    if verdict == "unset":
        return _error(409, "Set a PIN first (Settings, Team).")
    if verdict == "locked":
        return _error(423, "Too many wrong PINs. Try again in 15 minutes.")
    if verdict != "ok":
        return _error(403, "That PIN is not right.")
    removed = tables.delete_table_permanently(request.match_info["table_id"], str(body.get("typed", "")))
    return web.json_response({"ok": True, "rows_removed": removed})


# ------------------------------------------------------------------ rows
@route(*TENANT_ROLES)
async def query_rows(request, tables, records):
    body = await _json_body(request)
    return web.json_response(tables.rows(request.match_info["table_id"], filters=body.get("filters") or [], order_by=str(body.get("order_by") or "_id"),
                                         descending=body.get("descending") is True, limit=min(int(body.get("limit") or 50), 200), offset=max(int(body.get("offset") or 0), 0)))


@route(*WRITERS)
async def add_row(request, tables, records):
    body = await _json_body(request)
    return web.json_response({"id": tables.insert(request.match_info["table_id"], body.get("values") or {})}, status=201)


@route(*WRITERS)
async def edit_row(request, tables, records):
    body = await _json_body(request)
    tables.update(request.match_info["table_id"], int(request.match_info["row_id"]), body.get("values") or {})
    return web.json_response({"ok": True})


@route(*DESIGNERS)
async def delete_row(request, tables, records):
    tables.delete(request.match_info["table_id"], int(request.match_info["row_id"]))
    return web.json_response({"ok": True})


@route(*DESIGNERS)
async def import_rows(request, tables, records):
    body = await _file_body(request)
    text = str(body.get("csv", ""))
    return web.json_response(tables.import_csv(request.match_info["table_id"], text, mapping=body.get("mapping") or None, dry_run=body.get("dry_run") is True))


@route(*roles_for("records.export"))
async def export_rows(request, tables, records):
    table = tables.get_table(request.match_info["table_id"])
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", table["label"]).strip("-") or "table"
    return web.Response(text=tables.export_csv(table["id"]), content_type="text/csv", charset="utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@route(*OWNER)
async def backup(request, tables, records):
    """A .munshibak file of the whole shop database, for the owner to keep somewhere safe (it restores with the recovery key)."""
    from munshi_agent.localdb.backup import create_backup

    with tempfile.TemporaryDirectory() as scratch:
        path = create_backup(records.db, records.directory, scratch)
        data = Path(path).read_bytes()
        name = Path(path).name
    return web.Response(body=data, content_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ designing with Munshi
@route(*DESIGNERS)
async def design(request, tables, records):
    from . import table_designer

    body = await _json_body(request)
    conversation = [m for m in (body.get("conversation") or []) if isinstance(m, dict)][-16:]
    table = tables.get_table(body["table_id"]) if body.get("table_id") else None
    existing = [t["label"] for t in tables.list_tables()]
    assistant = request.app.get(ASSISTANT)
    llm = assistant.primary if assistant is not None else None
    reply = await table_designer.design(llm, conversation, current=_public_table(table) if table else None, existing=existing, types=list(records.TYPES))
    return web.json_response(reply)


@route(*DESIGNERS)
async def propose_from_file(request, tables, records):
    """Read a CSV's headings and first rows and propose a table for it: column names from the headings, types from the values."""
    from . import table_designer

    body = await _file_body(request)
    text = str(body.get("csv", ""))
    if not text.strip():
        return _error(400, "The file is empty.")
    rows = list(csv.reader(io.StringIO(text[:200_000])))
    if not rows or not any(h.strip() for h in rows[0]):
        return _error(400, "The first row of the file must name the columns.")
    proposal = table_designer.from_csv(rows[0], rows[1:51], filename=str(body.get("filename", "")))
    return web.json_response({"proposal": proposal, "sample": rows[1:6], "headings": rows[0], "row_estimate": max(0, text.count("\n") - 1)})


def add_record_routes(app: web.Application) -> None:
    r = app.router
    r.add_get("/api/records", list_tables)
    r.add_post("/api/records/tables", create_table)
    r.add_post("/api/records/design", design)
    r.add_post("/api/records/from-file", propose_from_file)
    r.add_get("/api/records/backup", backup)
    r.add_get("/api/records/tables/{table_id}", get_table)
    r.add_post("/api/records/tables/{table_id}/change", change_table)
    r.add_post("/api/records/tables/{table_id}/archive", archive_table)
    r.add_post("/api/records/tables/{table_id}/restore", restore_table)
    r.add_post("/api/records/tables/{table_id}/delete", delete_table)
    r.add_post("/api/records/tables/{table_id}/rows/query", query_rows)
    r.add_post("/api/records/tables/{table_id}/rows", add_row)
    r.add_post("/api/records/tables/{table_id}/rows/{row_id}", edit_row)
    r.add_post("/api/records/tables/{table_id}/rows/{row_id}/delete", delete_row)
    r.add_post("/api/records/tables/{table_id}/import", import_rows)
    r.add_get("/api/records/tables/{table_id}/export", export_rows)

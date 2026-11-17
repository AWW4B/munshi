"""Local HTTP API for the shop's database, served on 127.0.0.1 to the Munshi Desktop window (product plan M4.5).

It never listens on a network address. Every request needs the per-start secret in `Authorization: Bearer ...` (handed to the window
by the shell, never placed in a URL) and a loopback Host header, the same boundary the POS discovery setup screen uses. The cloud
and the phones can NOT reach this API; they reach the shop only through the authenticated cloud link.
"""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from aiohttp import web

from . import backup
from .custom import CustomTables, CustomTableError

DB = web.AppKey("shop_db", object)
SECRET = web.AppKey("secret", str)
DIRECTORY = web.AppKey("directory", Path)
MAX_BODY = 6 * 1024 * 1024          # a CSV import is the largest legitimate body


def _json(data, status=200) -> web.Response:
    return web.json_response(data, status=status)


def _error(status: int, message: str) -> web.Response:
    return web.json_response({"error": message}, status=status)


# The "Shop data" window ships inside Munshi Desktop; its pages have these origins and call this API across origins.
APP_ORIGINS = {"http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"}


@web.middleware
async def boundary(request: web.Request, handler):
    if (request.host or "").split(":")[0] not in {"127.0.0.1", "localhost", "[::1]", "::1"}:
        return _error(403, "This API only answers on the local computer.")
    origin = request.headers.get("Origin", "")
    if request.method == "OPTIONS":      # the browser's preflight carries no secret; it only learns which origins may call
        return _cors(web.Response(status=204), origin)
    supplied = request.headers.get("Authorization", "")
    if not secrets.compare_digest(supplied, "Bearer " + request.app[SECRET]):
        return _cors(_error(401, "Not authorised."), origin)
    return _cors(await _guarded(request, handler), origin)


def _cors(response: web.StreamResponse, origin: str) -> web.StreamResponse:
    if origin in APP_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST"
        response.headers["Vary"] = "Origin"
    return response


async def _guarded(request: web.Request, handler):
    try:
        return await handler(request)
    except CustomTableError as exc:
        return _error(400, str(exc))
    except backup.BackupError as exc:
        return _error(400, str(exc))
    except web.HTTPException:
        raise
    except Exception:  # noqa: BLE001 - never show the owner a traceback or a file path
        return _error(500, "Something went wrong. Nothing was changed.")


async def _body(request: web.Request) -> dict:
    try:
        data = json.loads(await request.read() or b"{}")
    except ValueError:
        raise CustomTableError("The request was not valid JSON.") from None
    if not isinstance(data, dict):
        raise CustomTableError("Send a JSON object.")
    return data


def _tables(request: web.Request) -> CustomTables:
    return CustomTables(request.app[DB], actor="owner")


async def status(request: web.Request) -> web.Response:
    db = request.app[DB]
    from .keys import KeyFile

    keyfile = KeyFile(request.app[DIRECTORY] / "keys.json")
    return _json({"encryption": db.encryption, "key_protection": keyfile.protection() if keyfile.exists() else None, "schema_version": db.schema_version,
                  "database_bytes": db.path.stat().st_size, "tables": len(_tables(request).list_tables())})


async def list_tables(request: web.Request) -> web.Response:
    return _json({"tables": _tables(request).list_tables(include_archived=request.query.get("archived") == "1")})


async def create_table(request: web.Request) -> web.Response:
    body = await _body(request)
    return _json(_tables(request).create_table(body.get("label"), body.get("columns"), body.get("description", "")), 201)


async def get_table(request: web.Request) -> web.Response:
    return _json(_tables(request).get_table(request.match_info["table_id"]))


async def add_column(request: web.Request) -> web.Response:
    return _json(_tables(request).add_column(request.match_info["table_id"], await _body(request)), 201)


async def rename_table(request: web.Request) -> web.Response:
    return _json(_tables(request).rename_table(request.match_info["table_id"], (await _body(request)).get("label")))


async def rename_column(request: web.Request) -> web.Response:
    return _json(_tables(request).rename_column(request.match_info["table_id"], request.match_info["column_id"], (await _body(request)).get("label")))


async def archive_column(request: web.Request) -> web.Response:
    return _json(_tables(request).archive_column(request.match_info["table_id"], request.match_info["column_id"]))


async def archive_table(request: web.Request) -> web.Response:
    _tables(request).archive_table(request.match_info["table_id"])
    return _json({"ok": True})


async def restore_table(request: web.Request) -> web.Response:
    return _json(_tables(request).restore_table(request.match_info["table_id"]))


async def delete_table(request: web.Request) -> web.Response:
    deleted = _tables(request).delete_table_permanently(request.match_info["table_id"], (await _body(request)).get("typed_label", ""))
    return _json({"ok": True, "rows_deleted": deleted})


async def query_rows(request: web.Request) -> web.Response:
    body = await _body(request)
    return _json(_tables(request).rows(request.match_info["table_id"], body.get("filters"), body.get("order_by", "_id"), bool(body.get("descending")),
                                       int(body.get("limit", 100)), int(body.get("offset", 0))))


async def insert_row(request: web.Request) -> web.Response:
    row_id = _tables(request).insert(request.match_info["table_id"], (await _body(request)).get("values", {}))
    return _json({"_id": row_id}, 201)


async def update_row(request: web.Request) -> web.Response:
    _tables(request).update(request.match_info["table_id"], int(request.match_info["row_id"]), (await _body(request)).get("values", {}))
    return _json({"ok": True})


async def delete_row(request: web.Request) -> web.Response:
    _tables(request).delete(request.match_info["table_id"], int(request.match_info["row_id"]))
    return _json({"ok": True})


async def import_rows(request: web.Request) -> web.Response:
    body = await _body(request)
    return _json(_tables(request).import_csv(request.match_info["table_id"], str(body.get("csv", "")), body.get("mapping"), bool(body.get("dry_run"))))


async def export_rows(request: web.Request) -> web.Response:
    text = _tables(request).export_csv(request.match_info["table_id"])
    return web.Response(text=text, content_type="text/csv", headers={"Content-Disposition": 'attachment; filename="export.csv"'})


async def make_backup(request: web.Request) -> web.Response:
    destination = (await _body(request)).get("destination") or str(request.app[DIRECTORY] / "backups")
    file = backup.create_backup(request.app[DB], request.app[DIRECTORY], destination, keep=14)
    return _json({"file": str(file), "bytes": file.stat().st_size}, 201)


def create_local_app(db, directory: str | Path, secret: str | None = None) -> web.Application:
    app = web.Application(middlewares=[boundary], client_max_size=MAX_BODY)
    app[DB], app[DIRECTORY], app[SECRET] = db, Path(directory), secret or secrets.token_urlsafe(32)
    r = app.router
    r.add_get("/api/status", status)
    r.add_get("/api/tables", list_tables)
    r.add_post("/api/tables", create_table)
    r.add_get("/api/tables/{table_id}", get_table)
    r.add_post("/api/tables/{table_id}/columns", add_column)
    r.add_post("/api/tables/{table_id}/rename", rename_table)
    r.add_post("/api/tables/{table_id}/columns/{column_id}/rename", rename_column)
    r.add_post("/api/tables/{table_id}/columns/{column_id}/archive", archive_column)
    r.add_post("/api/tables/{table_id}/archive", archive_table)
    r.add_post("/api/tables/{table_id}/restore", restore_table)
    r.add_post("/api/tables/{table_id}/delete", delete_table)
    r.add_post("/api/tables/{table_id}/rows/query", query_rows)
    r.add_post("/api/tables/{table_id}/rows", insert_row)
    r.add_post("/api/tables/{table_id}/rows/{row_id}", update_row)
    r.add_post("/api/tables/{table_id}/rows/{row_id}/delete", delete_row)
    r.add_post("/api/tables/{table_id}/import", import_rows)
    r.add_get("/api/tables/{table_id}/export", export_rows)
    r.add_post("/api/backup", make_backup)
    return app

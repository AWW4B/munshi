"""Generic records API for Business Builder tables.

Every identifier comes from the metadata allowlist (bb_tables/bb_fields) —
never from raw user text. All values go in as SQL parameters.
"""
import csv
import io
import json
import zipfile

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi import UploadFile, File, Form

from ..db import atomic, get_db, shop_now
from .. import audit
from ..builder import (
    BuilderError, coerce_value, table_row, fields_for, field_dict, table_dict,
    CORE_REL_TARGETS, MAX_IMPORT_ROWS, MAX_IMPORT_BYTES,
    MAX_XLSX_UNCOMPRESSED_BYTES, MAX_XLSX_COMPRESSION_RATIO,
    prepare_record_values, check_unique_values, resolve_relation_display,
)
from ..routers.deps import current_user, ensure_can, biz_id, can
from ..security import role_of

router = APIRouter(prefix="/api/records", tags=["records"])


def _field_can_view(f: dict, user) -> bool:
    """Field-level permission: roles can be denied viewing a field.
    Unlisted roles keep the default (visible)."""
    role = role_of(user)
    if role in ("owner", "superadmin"):
        return True
    rule = ((f.get("settings") or {}).get("perms") or {}).get(role)
    if rule is None:
        return True
    return bool(rule.get("view", True))


def _field_can_edit(f: dict, user) -> bool:
    role = role_of(user)
    if role in ("owner", "superadmin"):
        return True
    rule = ((f.get("settings") or {}).get("perms") or {}).get(role)
    if rule is None:
        return True
    return bool(rule.get("edit", True))


def _visible_fields(fields, user):
    """The single read-side field ACL used by every records response."""
    return [f for f in fields if _field_can_view(f, user)]


def _hide_fields(fields, user, item: dict):
    """Backward-compatible redaction for callers with an already-built row."""
    for f in fields:
        if not _field_can_view(f, user):
            item[f["col_name"]] = None
            if f["col_name"] + "__display" in item:
                item[f["col_name"] + "__display"] = None
    return item


def _table_for_read(conn, t, fields, user):
    visible = {f["id"] for f in _visible_fields(fields, user)}
    data = table_dict(conn, t)
    data["fields"] = [f for f in data["fields"] if f["id"] in visible]
    return data


def _enforce_edit_perms(fields, payload, user):
    """Reject attempts to write fields the role cannot edit."""
    for f in fields:
        if f["ftype"] in ("autonumber", "calculated"):
            continue
        if not _field_can_edit(f, user) and f["col_name"] in payload:
            raise HTTPException(
                403, f"Your role is not allowed to set '{f['name']}'.")


def _ctx(conn, tname, user=None):
    t = table_row(conn, tname)
    if user is not None and (t["business_id"] or 1) != biz_id(user):
        raise HTTPException(404, "List not found")  # business isolation
    fields = [field_dict(f) for f in fields_for(conn, t["id"])]
    return t, {f["name"]: f for f in fields}, fields


def _field_by_col(fields, col):
    return next((f for f in fields if f["col_name"] == col), None)


def _display_value(conn, f, value, business_id=None, user=None):
    """Resolve a relation label only inside the source record's tenant."""
    if value in (None, ""):
        return None
    target = (f["settings"] or {}).get("target")
    try:
        if target and target.startswith("cx_"):
            tt = table_row(conn, target, business_id=business_id)
            df = conn.execute(
                "SELECT * FROM bb_fields WHERE id=? AND table_id=?",
                (tt["display_field_id"], tt["id"])).fetchone()
            if df:
                if user is not None and not _field_can_view(field_dict(df), user):
                    return None
                row = conn.execute(
                    f'SELECT "{df["col_name"]}" v FROM "{tt["tname"]}" '
                    "WHERE id=?", (value,)).fetchone()
                return row["v"] if row else None
        elif target in CORE_REL_TARGETS:
            label_col = CORE_REL_TARGETS[target]  # allowlisted constant
            sql = f"SELECT {label_col} v FROM {target} WHERE id=?"
            params = [value]
            if business_id is not None:
                sql += " AND business_id=?"
                params.append(business_id)
            row = conn.execute(sql, params).fetchone()
            return row["v"] if row else None
    except BuilderError:
        return None
    return None


def _serialize_row(conn, t, fields, row, user=None):
    if user is not None:
        fields = _visible_fields(fields, user)
    out = {"id": row["id"], "created_at": row["created_at"],
           "updated_at": row["updated_at"], "created_by": row["created_by"],
           "is_archived": row["is_archived"]}
    for f in fields:
        v = row[f["col_name"]]
        if f["ftype"] == "multiselect" and v:
            try:
                v = json.loads(v)
            except Exception:
                pass
        if f["ftype"] == "relation":
            out[f["col_name"]] = v
            out[f["col_name"] + "__display"] = _display_value(
                conn, f, v, t["business_id"], user)
        if f["ftype"] == "relation_multi":
            ids = []
            if v:
                try:
                    ids = json.loads(v)
                except Exception:
                    ids = []
            out[f["col_name"]] = ids
            out[f["col_name"] + "__display"] = [
                _display_value(conn, f, i, t["business_id"], user) for i in ids]
            continue
        if f["ftype"] == "yesno":
            out[f["col_name"]] = bool(v)
        elif f["ftype"] == "calculated":
            try:
                out[f["col_name"]] = float(v) if v not in (None, "") else v
            except (TypeError, ValueError):
                out[f["col_name"]] = v
        else:
            out[f["col_name"]] = v
    return out


@router.get("/{tname}")
def list_records(tname: str, request: Request, q: str = "", page: int = 1,
                 page_size: int = 25, sort: str = "", dir: str = "desc",
                 archived: int = 0, user=Depends(current_user),
                 conn=Depends(get_db)):
    t, by_name, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "view")
    tname = t["tname"]
    readable = _visible_fields(fields, user)
    where, params = ["is_archived=?"], [archived]
    if q:
        searchable = [f for f in readable if f["settings"].get("searchable")]
        if searchable:
            conds = " OR ".join(f'"{f["col_name"]}" LIKE ?' for f in searchable)
            where.append(f"({conds})")
            params += [f"%{q}%"] * len(searchable)
    for key, val in request.query_params.items():
        if not key.startswith("f_"):
            continue
        f = _field_by_col(readable, key[2:])
        if f is not None and val not in ("", None):
            where.append(f'"{f["col_name"]}" = ?')
            params.append(coerce_value(f, val))
    wsql = " AND ".join(where)
    total = conn.execute(
        f'SELECT COUNT(*) c FROM "{tname}" WHERE {wsql}', params).fetchone()["c"]
    sort_col = "id"
    if sort:
        f = _field_by_col(readable, sort)
        if f:
            sort_col = f["col_name"]
    direction = "ASC" if (dir or "").lower() == "asc" else "DESC"
    page_size = min(max(page_size, 1), 200)
    rows = conn.execute(
        f'SELECT * FROM "{tname}" WHERE {wsql} '
        f'ORDER BY "{sort_col}" {direction} LIMIT ? OFFSET ?',
        (*params, page_size, (page - 1) * page_size)).fetchall()
    items = [_serialize_row(conn, t, fields, r, user) for r in rows]
    return {"table": _table_for_read(conn, t, fields, user), "items": items,
            "total": total, "page": page, "page_size": page_size}


def _check_relation_exists(conn, f, value, business_id=None):
    # Kept as a small compatibility wrapper for extensions using this helper.
    from ..builder import validate_relation_record
    validate_relation_record(conn, f, value, business_id)


@router.post("/{tname}")
@atomic
def create_record(tname: str, payload: dict = Body(...),
                  user=Depends(current_user), conn=Depends(get_db)):
    t, by_name, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "add")
    _enforce_edit_perms(fields, payload, user)
    tname = t["tname"]
    prepared = prepare_record_values(conn, t, fields, payload,
                                     business_id=t["business_id"])
    cols = list(prepared["assignments"])
    params = [prepared["assignments"][c] for c in cols]
    row_values = prepared["changed"]
    collist = ",".join(f'"{c}"' for c in cols)
    ph = ",".join("?" * len(cols))
    cur = conn.execute(
        f'INSERT INTO "{tname}"({collist}, created_at, updated_at, created_by) '
        f"VALUES({ph},?,?,?)", (*params, shop_now(), shop_now(), user["id"]))
    rid = cur.lastrowid
    audit.log_record_change(conn, user["id"], "create", tname, rid, None,
                            row_values)
    row = conn.execute(f'SELECT * FROM "{tname}" WHERE id=?', (rid,)).fetchone()
    return _serialize_row(conn, t, fields, row, user)


def _incoming_relation_fields(conn, tname, business_id):
    rows = conn.execute(
        "SELECT bf.*, bt.name AS from_name, bt.tname AS from_tname "
        "FROM bb_fields bf JOIN bb_tables bt ON bt.id=bf.table_id "
        "WHERE bf.ftype IN ('relation','relation_multi') AND bf.is_archived=0 "
        "AND bt.is_archived=0 AND bt.business_id=?", (business_id,)).fetchall()
    for f in rows:
        if (json.loads(f["settings"] or "{}").get("target") == tname):
            yield f


def _records_referencing(conn, f, record_id, limit=None):
    if f["ftype"] == "relation":
        # Keep identifiers quoted and values parameterized; this branch does
        # not need JSON1, which also keeps multi-relations portable.
        sql = (f'SELECT id, "{f["col_name"]}" ref FROM "{f["from_tname"]}" '
               f'WHERE "{f["col_name"]}"=? AND is_archived=0')
        if limit:
            sql += f" LIMIT {int(limit)}"
        return conn.execute(sql, (record_id,)).fetchall()
    rows = conn.execute(
        f'SELECT id, "{f["col_name"]}" ref FROM "{f["from_tname"]}" '
        f'WHERE "{f["col_name"]}" IS NOT NULL AND is_archived=0').fetchall()
    found = []
    for row in rows:
        try:
            ids = json.loads(row["ref"] or "[]")
        except (TypeError, ValueError):
            continue
        if record_id in ids:
            found.append(row)
            if limit and len(found) >= limit:
                break
    return found


@router.get("/{tname}/{record_id:int}")
def get_record(tname: str, record_id: int, user=Depends(current_user),
               conn=Depends(get_db)):
    t, _, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "view")
    row = conn.execute(f'SELECT * FROM "{t["tname"]}" WHERE id=?',
                       (record_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    out = _serialize_row(conn, t, fields, row, user)
    links = []
    for f in _incoming_relation_fields(conn, t["tname"], t["business_id"]):
        source = table_row(conn, f["table_id"], by="id",
                           business_id=t["business_id"])
        if not can(table_dict(conn, source), user, "view") or not _field_can_view(
                field_dict(f), user):
            continue
        rows = _records_referencing(conn, f, record_id, limit=10)
        if rows:
            links.append({"list": f["from_name"], "tname": f["from_tname"],
                          "field": f["name"], "count": len(rows),
                          "ids": [r["id"] for r in rows]})
    out["linked"] = links
    return out


@router.get("/{tname}/{record_id:int}/history")
def record_history(tname: str, record_id: int, user=Depends(current_user),
                   conn=Depends(get_db)):
    """Activity history for one record (changes are logged automatically)."""
    t, _, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "view")
    exists = conn.execute(
        f'SELECT 1 FROM "{t["tname"]}" WHERE id=?', (record_id,)).fetchone()
    if not exists:
        raise HTTPException(404, "Record not found")
    rows = conn.execute(
        "SELECT a.id, a.action, a.details, a.created_at, u.username "
        "FROM audit_log a LEFT JOIN users u ON u.id=a.user_id "
        "WHERE a.entity=? AND a.entity_id=? AND a.action IN "
        "('create','update','archive','restore','import') "
        "ORDER BY a.id DESC LIMIT 100",
        (t["tname"], record_id)).fetchall()
    items = []
    for r in rows:
        try:
            details = json.loads(r["details"] or "{}")
        except Exception:
            details = {}
        hidden = {key for f in fields if not _field_can_view(f, user)
                  for key in (f["name"], f["col_name"])}
        display_field = next((f for f in fields
                              if f["id"] == t["display_field_id"]), None)
        if display_field and not _field_can_view(display_field, user):
            hidden.add("display")

        def redact(value):
            if isinstance(value, dict):
                return {k: (None if k in hidden else redact(v))
                        for k, v in value.items()}
            if isinstance(value, list):
                return [redact(v) for v in value]
            return value

        items.append({"id": r["id"], "action": r["action"],
                      "when": r["created_at"], "by": r["username"],
                      "changes": redact(details.get("changes") or details)})
    return {"items": items}


def _enforce_workflow(fields, payload, row, user):
    for f in fields:
        if f["ftype"] != "dropdown" or f["col_name"] not in payload:
            continue
        wf = (f.get("settings") or {}).get("workflow") or {}
        if not isinstance(wf, dict) or not wf.get("transitions"):
            continue
        old, new = row[f["col_name"]] or "", payload[f["col_name"]] or ""
        if old == new:
            continue
        if wf.get("approval_roles") and role_of(user) not in wf["approval_roles"]:
            raise HTTPException(
                403, f"Changing '{f['name']}' requires an approved role.")
        allowed = wf["transitions"].get(old)
        if allowed is None:
            if old:
                raise HTTPException(
                    403, f"'{f['name']}' cannot move from '{old}' — "
                         "no transition is defined for this state.")
        elif new not in allowed:
            raise HTTPException(
                403, f"'{f['name']}' cannot move from '{old or '(empty)'}' "
                     f"to '{new}'. Allowed: {', '.join(allowed) or 'none'}.")


@router.put("/{tname}/{record_id:int}")
@atomic
def update_record(tname: str, record_id: int, payload: dict = Body(...),
                  user=Depends(current_user), conn=Depends(get_db)):
    t, _, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "edit")
    tname = t["tname"]
    row = conn.execute(f'SELECT * FROM "{tname}" WHERE id=?',
                       (record_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    # concurrency: refuse to overwrite someone else's edit
    expected = payload.get("_expected_updated_at")
    if expected and expected != row["updated_at"]:
        raise HTTPException(409, "This record was changed by someone else "
                                 "while you were editing. Reload and try again.")
    old_values = {f["name"]: row[f["col_name"]] for f in fields}
    _enforce_edit_perms(fields, payload, user)
    _enforce_workflow(fields, payload, row, user)
    prepared = prepare_record_values(conn, t, fields, payload, old_row=row,
                                     business_id=t["business_id"])
    new_values = prepared["changed"]
    sets = [f'"{c}"=?' for c in prepared["assignments"]]
    params = list(prepared["assignments"].values())
    if sets:
        conn.execute(
            f'UPDATE "{tname}" SET {", ".join(sets)}, updated_at=? WHERE id=?',
            (*params, shop_now(), record_id))
    audit.log_record_change(conn, user["id"], "update", tname, record_id,
                            old_values, new_values)
    row = conn.execute(f'SELECT * FROM "{tname}" WHERE id=?',
                       (record_id,)).fetchone()
    return _serialize_row(conn, t, fields, row, user)


@router.post("/{tname}/{record_id:int}/archive")
@atomic
def archive_record(tname: str, record_id: int, user=Depends(current_user),
                   conn=Depends(get_db)):
    """Soft delete with relation on_delete rules (block / set null / archive)."""
    t, _, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "delete")
    tname = t["tname"]
    row = conn.execute(f'SELECT * FROM "{tname}" WHERE id=? AND is_archived=0',
                       (record_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Record not found")
    _enforce_on_delete(conn, tname, record_id, t["business_id"])
    conn.execute(f'UPDATE "{tname}" SET is_archived=1, updated_at=? WHERE id=?',
                 (shop_now(), record_id))
    audit.log(conn, user["id"], "archive", tname, record_id,
              {"display": _display_for(conn, t, record_id)})
    return {"ok": True}


def _display_for(conn, t, record_id):
    df = conn.execute("SELECT col_name FROM bb_fields WHERE id=? AND table_id=?",
                      (t["display_field_id"], t["id"])).fetchone()
    if not df:
        return f"#{record_id}"
    row = conn.execute(f'SELECT "{df["col_name"]}" v FROM "{t["tname"]}" '
                       "WHERE id=?", (record_id,)).fetchone()
    return row["v"] if row else f"#{record_id}"


def _enforce_on_delete(conn, tname, record_id, business_id=None):
    if business_id is None:
        t = table_row(conn, tname)
        business_id = t["business_id"]
    for f in _incoming_relation_fields(conn, tname, business_id):
        st = json.loads(f["settings"] or "{}")
        rule = st.get("on_delete", "block")
        ref = _records_referencing(conn, f, record_id)
        if not ref:
            continue
        if rule == "block" or rule not in ("set_null", "archive"):
            raise HTTPException(
                409, f"Cannot archive: {len(ref)} record(s) in "
                     f"'{f['from_name']}' still point to it. Remove those "
                     "links first.")
        ids = [r["id"] for r in ref]
        ph = ",".join("?" * len(ids))
        if rule == "archive":
            conn.execute(
                f'UPDATE "{f["from_tname"]}" SET is_archived=1, updated_at=? '
                f'WHERE id IN ({ph})', (shop_now(), *ids))
        elif f["ftype"] == "relation":
            conn.execute(
                f'UPDATE "{f["from_tname"]}" SET "{f["col_name"]}"=NULL, '
                f'updated_at=? WHERE id IN ({ph})', (shop_now(), *ids))
        else:
            for row in ref:
                remaining = [i for i in json.loads(row["ref"] or "[]")
                             if i != record_id]
                conn.execute(
                    f'UPDATE "{f["from_tname"]}" SET "{f["col_name"]}"=?, '
                    "updated_at=? WHERE id=?",
                    (json.dumps(remaining), shop_now(), row["id"]))


@router.post("/{tname}/{record_id:int}/restore")
@atomic
def restore_record(tname: str, record_id: int, user=Depends(current_user),
                   conn=Depends(get_db)):
    t, _, _ = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "delete")
    conn.execute(f'UPDATE "{t["tname"]}" SET is_archived=0, updated_at=? '
                 "WHERE id=?", (shop_now(), record_id))
    audit.log(conn, user["id"], "restore", t["tname"], record_id, {})
    return {"ok": True}


@router.post("/{tname}/bulk")
@atomic
def bulk_edit(tname: str, payload: dict = Body(...),
              user=Depends(current_user), conn=Depends(get_db)):
    """Bulk actions: archive many rows, or set one field on many rows."""
    t, _, fields = _ctx(conn, tname, user)
    action = payload.get("action")
    ids = [int(i) for i in (payload.get("ids") or [])]
    if not ids:
        raise HTTPException(400, "Select at least one row.")
    ph = ",".join("?" * len(ids))
    if action == "archive":
        ensure_can(table_dict(conn, t), user, "delete")
        for rid in ids:
            _enforce_on_delete(conn, t["tname"], rid, t["business_id"])
        conn.execute(
            f'UPDATE "{t["tname"]}" SET is_archived=1, updated_at=? '
            f"WHERE id IN ({ph})", (shop_now(), *ids))
        audit.log(conn, user["id"], "bulk-archive", t["tname"], None,
                  {"count": len(ids)})
        return {"ok": True, "updated": len(ids)}
    if action == "set_field":
        ensure_can(table_dict(conn, t), user, "edit")
        f = _field_by_col(fields, payload.get("field") or "")
        if not f or f["ftype"] in ("autonumber", "calculated"):
            raise HTTPException(400, "Choose an editable field.")
        field_payload = {f["col_name"]: payload.get("value")}
        _enforce_edit_perms(fields, field_payload, user)
        rows = conn.execute(
            f'SELECT * FROM "{t["tname"]}" WHERE id IN ({ph})', ids).fetchall()
        for row in rows:
            _enforce_workflow(fields, field_payload, row, user)
            prepared = prepare_record_values(
                conn, t, fields, field_payload, old_row=row,
                allowed_cols={f["col_name"]}, business_id=t["business_id"])
            assignments = prepared["assignments"]
            sets = ",".join(f'"{c}"=?' for c in assignments)
            conn.execute(
                f'UPDATE "{t["tname"]}" SET {sets}, updated_at=? WHERE id=?',
                (*assignments.values(), shop_now(), row["id"]))
        v = coerce_value(f, payload.get("value"))
        audit.log(conn, user["id"], "bulk-edit", t["tname"], None,
                  {"field": f["name"], "value": v, "count": len(rows)})
        return {"ok": True, "updated": len(rows)}
    raise HTTPException(400, "Unknown bulk action.")


# ---------------- CSV import / export ----------------
NUMERICLIKE = {"number", "decimal", "currency", "percentage", "yesno",
               "relation"}


def _spreadsheet_safe(value):
    """Neutralize formulas, including leading-whitespace/control variants."""
    if isinstance(value, str):
        stripped = value.lstrip(" \t\r\n")
        if value[:1] in ("\t", "\r", "\n") or (
                stripped and stripped[0] in ("=", "+", "-", "@")):
            return "'" + value
    return value


def _export_value(conn, t, f, v, user):
    if f["ftype"] == "relation":
        v = _display_value(conn, f, v, t["business_id"], user)
    elif f["ftype"] == "relation_multi" and v:
        try:
            ids = json.loads(v)
            v = ";".join(str(_display_value(
                conn, f, i, t["business_id"], user)) for i in ids)
        except (TypeError, ValueError):
            pass
    elif f["ftype"] == "multiselect" and v:
        try:
            v = ", ".join(json.loads(v))
        except (TypeError, ValueError):
            pass
    return _spreadsheet_safe("" if v is None else v)


@router.get("/{tname}/export")
def export_csv(tname: str, format: str = "csv",
               user=Depends(current_user), conn=Depends(get_db)):
    t, _, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "export")
    if format == "xlsx":
        return _export_xlsx(conn, t, fields, user)
    fields = _visible_fields(fields, user)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id"] + [_spreadsheet_safe(f["name"]) for f in fields])
    for r in conn.execute(f'SELECT * FROM "{t["tname"]}" ORDER BY id'):
        out = [r["id"]]
        out.extend(_export_value(conn, t, f, r[f["col_name"]], user)
                   for f in fields)
        writer.writerow(out)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]), media_type="text/csv",
        headers={"Content-Disposition":
                 f'attachment; filename="{t["tname"]}.csv"'})


def _export_xlsx(conn, t, fields, user):
    """Real Excel export (.xlsx) for spreadsheets and print-outs."""
    fields = _visible_fields(fields, user)
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = Workbook()
    ws = wb.active
    ws.title = (t["name"] or "Data")[:31]
    ws.append(["id"] + [f["name"] for f in fields])
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in conn.execute(f'SELECT * FROM "{t["tname"]}" ORDER BY id'):
        out = [r["id"]]
        for f in fields:
            v = r[f["col_name"]]
            if f["ftype"] == "relation":
                v = _display_value(conn, f, v)
            elif f["ftype"] == "relation_multi" and v:
                try:
                    ids = json.loads(v)
                    v = ";".join(str(_display_value(conn, f, i))
                                 for i in ids)
                except Exception:
                    pass
            elif f["ftype"] == "multiselect" and v:
                try:
                    v = ", ".join(json.loads(v))
                except Exception:
                    pass
            out.append("" if v is None else v)
        ws.append(out)
    for i, f in enumerate(fields, start=2):
        ws.column_dimensions[get_column_letter(i)].width = max(
            12, min(len(f["name"]) + 4, 40))
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return StreamingResponse(
        iter([bio.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument"
                   ".spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f'attachment; filename="{t["tname"]}.xlsx"'})


@router.get("/{tname}/template")
def csv_template(tname: str, user=Depends(current_user),
                 conn=Depends(get_db)):
    t, _, fields = _ctx(conn, tname, user)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([f["name"] for f in fields])
    example = []
    for f in fields:
        st = f["settings"] or {}
        if f["ftype"] in ("dropdown", "multiselect") and st.get("choices"):
            example.append(st["choices"][0])
        elif f["ftype"] in NUMERICLIKE:
            example.append("1")
        else:
            example.append("")
    writer.writerow(example)
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition":
                                      f'attachment; filename="{t["tname"]}'
                                      f'-template.csv"'})


def _resolve_relation_by_display(conn, f, disp):
    """Import maps a relation column by the target record's display value."""
    st = f["settings"] or {}
    target = st.get("target")
    if not target:
        raise BuilderError(f"No target list for relation '{f['name']}'.")
    if target.startswith("cx_"):
        tt = table_row(conn, target)
        df = conn.execute("SELECT col_name FROM bb_fields WHERE id=?",
                          (tt["display_field_id"],)).fetchone()
        if not df:
            raise BuilderError(f"The list '{tt['name']}' has no display field.")
        row = conn.execute(
            f'SELECT id FROM "{tt["tname"]}" WHERE "{df["col_name"]}"=?',
            (disp,)).fetchone()
    elif target in CORE_REL_TARGETS:
        row = conn.execute(
            f"SELECT id FROM {target} WHERE {CORE_REL_TARGETS[target]}=?",
            (disp,)).fetchone()
    else:
        raise BuilderError(
            f"'{f['name']}' points to an unknown list.")
    if not row:
        raise BuilderError(f"'{disp}' was not found in the list that "
                           f"'{f['name']}' points to.")
    return row["id"]


def _read_tabular(filename: str, raw: bytes):
    """Parse an uploaded CSV or XLSX file into a list of row-lists."""
    if (filename or "").lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        return [[("" if c is None else c) for c in row]
                for row in ws.iter_rows(values_only=True)]
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig",
                                                 errors="replace"))))


def _build_colmap(header, fields, mapping: str):
    """Auto-match header names to fields, or use the user's manual mapping
    (JSON: {column_index: field_name}) from the import-mapping dialog."""
    colmap = {}
    if mapping:
        try:
            mmap = {int(k): v for k, v in json.loads(mapping or "{}").items()}
        except ValueError:
            raise HTTPException(400, "The column mapping is not valid.")
        for i, fname in mmap.items():
            f = next((x for x in fields
                      if x["name"].strip().lower() ==
                      str(fname).strip().lower()), None)
            if not f:
                raise HTTPException(400, f"Mapped field '{fname}' does not "
                                         "exist in this list.")
            if f["ftype"] not in ("autonumber", "calculated"):
                colmap[int(i)] = f
    else:
        for i, h in enumerate(header):
            h = str(h).strip()
            f = next((x for x in fields
                      if x["name"].strip().lower() == h.lower()), None)
            if f and f["ftype"] not in ("autonumber", "calculated"):
                colmap[i] = f
    if not colmap:
        raise HTTPException(400, "No matching columns. Download the template "
                                 "first so header names match your fields, "
                                 "or map the columns manually.")
    return colmap


@router.post("/{tname}/import")
async def import_csv(tname: str, preview: int = 0,
                     file: UploadFile = File(...),
                     mapping: str = Form(""),
                     dup_field: str = Form(""),
                     dup_action: str = Form("skip"),
                     user=Depends(current_user), conn=Depends(get_db)):
    t, by_name, fields = _ctx(conn, tname, user)
    ensure_can(table_dict(conn, t), user, "add")
    reader = _read_tabular(file.filename, await file.read())
    if len(reader) < 2:
        raise HTTPException(400, "The file needs a header row and at least "
                                 "one data row.")
    header = [str(h) for h in reader[0]]
    colmap = _build_colmap(header, fields, mapping)
    if len(reader) - 1 > MAX_IMPORT_ROWS:
        raise HTTPException(400, f"Imports are limited to {MAX_IMPORT_ROWS} "
                                 "rows per file.")
    errors, good = [], []
    for n, raw in enumerate(reader[1:], start=2):
        if not any(str(x).strip() for x in raw):
            continue
        vals = {}
        try:
            for i, f in colmap.items():
                v = raw[i] if i < len(raw) else ""
                if f["ftype"] == "relation":
                    disp = str(v).strip()
                    v = _resolve_relation_by_display(conn, f, disp) \
                        if disp else None
                elif f["ftype"] == "relation_multi":
                    disp = str(v).strip()
                    if disp:
                        ids = [_resolve_relation_by_display(conn, f, d.strip())
                               for d in disp.split(";") if d.strip()]
                        v = json.dumps(sorted(set(ids)))
                    else:
                        v = "[]"
                elif f["ftype"] == "yesno":
                    v = 1 if str(v).strip().lower() in ("1", "true", "yes",
                                                        "y") else 0
                vals[f["col_name"]] = coerce_value(f, v)
        except (BuilderError, IndexError) as e:
            errors.append({"row": n, "error": str(e)})
            continue
        good.append(vals)

    # duplicate detection on one chosen field
    dup_field_col, dup_count, dup_samples = None, 0, []
    if dup_field:
        f = _field_by_col(fields, dup_field) or \
            next((x for x in fields if x["name"] == dup_field), None)
        if f:
            dup_field_col = f["col_name"]
            incoming = [g.get(dup_field_col) for g in good
                        if g.get(dup_field_col) not in (None, "")]
            existing = set()
            if incoming:
                ph = ",".join("?" * len(incoming))
                existing = {str(r[0]).strip().lower() for r in conn.execute(
                    f'SELECT "{dup_field_col}" FROM "{t["tname"]}" WHERE '
                    f'"{dup_field_col}" IS NOT NULL AND is_archived=0 AND '
                    f'"{dup_field_col}" IN ({ph})', incoming)}
            seen = set()
            for g in good:
                v = g.get(dup_field_col)
                if v in (None, ""):
                    continue
                key = str(v).strip().lower()
                if key in existing or key in seen:
                    dup_count += 1
                    if len(dup_samples) < 5:
                        dup_samples.append(v)
                seen.add(key)

    if preview:
        return {"preview": True, "rows": len(good), "errors": errors[:20],
                "error_count": len(errors),
                "matched_columns": [f["name"] for f in colmap.values()],
                "dup_count": dup_count,
                "dup_samples": [str(s) for s in dup_samples]}
    if errors:
        raise HTTPException(
            400, f"{len(errors)} row(s) failed validation (first: row "
                 f"{errors[0]['row']}: {errors[0]['error']}). Nothing was "
                 "imported. Fix the file or run a preview first.")
    if dup_count and dup_action == "error":
        raise HTTPException(
            400, f"{dup_count} row(s) duplicate existing records (e.g. "
                 f"{', '.join(str(s) for s in dup_samples)}). Choose 'skip "
                 "duplicates' or fix the data first.")
    if dup_count and dup_action == "skip" and dup_field_col:
        # skip in-file duplicates AND rows that already exist in the database
        seen, filtered = set(existing) if dup_field else set(), []
        for g in good:
            v = g.get(dup_field_col)
            key = None if v in (None, "") else str(v).strip().lower()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            filtered.append(g)
        good = filtered
    cols = [f["col_name"] for f in colmap.values()]
    collist = ",".join(f'"{c}"' for c in cols)
    ph = ",".join("?" * len(cols))
    for vals in good:
        conn.execute(
            f'INSERT INTO "{t["tname"]}"({collist}, created_at, updated_at, '
            f'created_by) VALUES({ph},?,?,?)',
            (*[vals.get(c) for c in cols], shop_now(), shop_now(), user["id"]))
    audit.log(conn, user["id"], "import", t["tname"], None,
              {"rows": len(good), "skipped_dups": dup_count})
    return {"ok": True, "imported": len(good), "skipped_dups": dup_count}



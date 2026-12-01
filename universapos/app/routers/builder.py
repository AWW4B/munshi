"""Business Builder API. Owner-only: only the Owner can create, change or
archive lists (tables) and fields."""
from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import atomic, get_db
from .. import builder, schema_ai
from . import ai
from ..builder import BuilderError, table_dict
from ..routers.deps import current_user, owner_only, biz_id

router = APIRouter(prefix="/api/builder", tags=["builder"],
                   dependencies=[Depends(owner_only)])


def _own(conn, table_id, user):
    """Fetch a list and 404 unless it belongs to the user's business."""
    t = builder.table_row(conn, table_id, by="id")
    if (t["business_id"] or 1) != biz_id(user):
        raise HTTPException(404, "List not found")
    return t


def _own_any(conn, table_id, user):
    """Like _own but also matches archived lists (restore / purge need them)."""
    t = conn.execute("SELECT * FROM bb_tables WHERE id=?",
                     (table_id,)).fetchone()
    if not t or (t["business_id"] or 1) != biz_id(user):
        raise HTTPException(404, "List not found")
    return t


@router.post("/propose")
def propose(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    """Lists suggested from a description. Nothing is created here."""
    words = str(payload.get("description") or "").strip()
    previous = payload.get("previous")
    if not 8 <= len(words) <= 1000 or len(str(previous or "")) > 20_000:
        raise HTTPException(400, "Describe what you want to keep in 8 to 1000 characters.")
    ai._may_use(conn, user)
    pipeline, cfg, key, base_url = ai._require_ai(conn, user)

    def llm(messages):
        return pipeline.llm(messages, json_mode=True, stage="schema", api_key=key, base_url=base_url,
                            model=cfg.OPENAI_MODEL, business_id=biz_id(user), username=user["username"])

    existing = [r["name"] for r in conn.execute(
        "SELECT name FROM bb_tables WHERE is_archived=0 AND business_id=?", (biz_id(user),))]
    try:
        reply = schema_ai.ask(llm, words, previous, existing)
    except BuilderError:
        raise
    except Exception:  # noqa: BLE001 - provider or network failure
        raise HTTPException(503, "The online assistant could not be reached just now. You can still use Create a list.")
    return schema_ai.check(conn, biz_id(user), reply)


@router.post("/apply")
def apply_proposal(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    """Create the lists the Owner approved. The suggestion is checked again here."""
    return {"created": schema_ai.apply(conn, user["id"], biz_id(user), payload)}


@router.get("/tables")
def list_tables(user=Depends(current_user), conn=Depends(get_db)):
    rows = conn.execute(
        "SELECT * FROM bb_tables WHERE is_archived=0 AND business_id=? "
        "ORDER BY name", (biz_id(user),)).fetchall()
    tables = [table_dict(conn, t) for t in rows]
    for table in tables:  # the name was checked when the list was made
        table["record_count"] = conn.execute(
            f'SELECT COUNT(*) c FROM "{table["tname"]}" WHERE is_archived=0').fetchone()["c"]
    return {"tables": tables,
            "field_types": builder.FTYPES}


@router.post("/tables")
def create_table(payload: dict = Body(...), user=Depends(current_user),
                 conn=Depends(get_db)):
    tid = builder.create_table(
        conn, user["id"], payload.get("name") or "",
        payload.get("fields") or [],
        icon=payload.get("icon") or "table",
        color=payload.get("color") or "#2563eb",
        description=payload.get("description") or "",
        business_id=biz_id(user))
    t = builder.table_row(conn, tid, by="id")
    return table_dict(conn, t)


@router.get("/tables/{table_id}")
def get_table(table_id: str, user=Depends(current_user), conn=Depends(get_db)):
    # Accept both numeric id and tname: the SPA links lists by name, but
    # some callers only have the id.
    key = table_id if str(table_id).isdigit() else \
        builder.table_row(conn, table_id)["id"]
    t = _own(conn, key, user)
    d = table_dict(conn, t)
    # also report which lists reference this one (incoming relations)
    refs = []
    for f in conn.execute(
        "SELECT bf.*, bt.tname AS from_table, bt.name AS from_name "
        "FROM bb_fields bf JOIN bb_tables bt ON bt.id=bf.table_id "
        "WHERE bf.ftype='relation' AND bf.is_archived=0 AND "
        "bt.is_archived=0"):
        st = __import__("json").loads(f["settings"] or "{}")
        if st.get("target") == t["tname"]:
            refs.append({"table": f["from_name"], "tname": f["from_table"],
                         "field": f["name"], "col": f["col_name"],
                         "on_delete": st.get("on_delete", "block")})
    d["referenced_by"] = refs
    return d


@router.patch("/tables/{table_id}")
def update_table(table_id: int, payload: dict = Body(...),
                 user=Depends(current_user), conn=Depends(get_db)):
    _own(conn, table_id, user)
    return builder.update_table_meta(conn, user["id"], table_id, payload)


@router.post("/tables/{table_id}/archive")
def archive_table(table_id: int, user=Depends(current_user),
                  conn=Depends(get_db)):
    _own(conn, table_id, user)
    builder.archive_table(conn, user["id"], table_id)
    return {"ok": True}


@router.post("/tables/{table_id}/restore")
def restore_table(table_id: int, user=Depends(current_user),
                  conn=Depends(get_db)):
    _own_any(conn, table_id, user)
    builder.restore_table(conn, user["id"], table_id)
    return {"ok": True}


@router.post("/tables/{table_id}/purge")
def purge_table(table_id: int, payload: dict = Body(...),
                user=Depends(current_user), conn=Depends(get_db)):
    _own_any(conn, table_id, user)
    builder.purge_table(conn, user["id"], table_id,
                        payload.get("confirm") or "")
    return {"ok": True}


@router.post("/tables/{table_id}/fields")
def add_field(table_id: int, payload: dict = Body(...),
              user=Depends(current_user), conn=Depends(get_db)):
    _own(conn, table_id, user)
    fid = builder.add_field(conn, user["id"], table_id, payload)
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?", (fid,)).fetchone()
    return builder.field_dict(f)


@router.post("/tables/{table_id}/fields/{field_id}/convert-preview")
def convert_preview(table_id: int, field_id: int, payload: dict = Body(...),
                    user=Depends(current_user), conn=Depends(get_db)):
    """Preview a field-type change: which rows convert cleanly, which don't.
    The user confirms (or fixes data manually via CSV) before anything runs."""
    _own(conn, table_id, user)
    return builder.convert_preview(conn, table_id, field_id,
                                   payload.get("ftype") or "")


@router.patch("/fields/{field_id}")
@atomic
def update_field(field_id: int, payload: dict = Body(...),
                 user=Depends(current_user), conn=Depends(get_db)):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?",
                     (field_id,)).fetchone()
    if not f:
        raise HTTPException(404, "Field not found")
    _own(conn, f["table_id"], user)
    if "name" in payload:
        builder.rename_field(conn, user["id"], f["table_id"], field_id,
                             payload["name"])
    if "ftype" in payload and payload["ftype"] != f["ftype"]:
        builder.change_field_type(conn, user["id"], f["table_id"], field_id,
                                  payload["ftype"])
    if "settings" in payload:
        builder.update_field_settings(conn, user["id"], f["table_id"], field_id,
                                      payload["settings"])
    if "formula" in payload:
        conn.execute("UPDATE bb_fields SET formula=? WHERE id=?",
                     (payload["formula"], field_id))
    if "display_order" in payload:
        conn.execute("UPDATE bb_fields SET display_order=? WHERE id=?",
                     (payload["display_order"], field_id))
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?", (field_id,)).fetchone()
    return builder.field_dict(f)


@router.post("/fields/{field_id}/archive")
def archive_field(field_id: int, user=Depends(current_user),
                  conn=Depends(get_db)):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?",
                     (field_id,)).fetchone()
    if not f:
        raise HTTPException(404, "Field not found")
    _own(conn, f["table_id"], user)
    builder.archive_field(conn, user["id"], f["table_id"], field_id)
    return {"ok": True}


@router.post("/fields/{field_id}/restore")
def restore_field(field_id: int, user=Depends(current_user),
                  conn=Depends(get_db)):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?",
                     (field_id,)).fetchone()
    if not f:
        raise HTTPException(404, "Field not found")
    _own(conn, f["table_id"], user)
    builder.restore_field(conn, user["id"], f["table_id"], field_id)
    return {"ok": True}


@router.post("/fields/{field_id}/purge")
def purge_field(field_id: int, user=Depends(current_user),
                conn=Depends(get_db)):
    f = conn.execute("SELECT * FROM bb_fields WHERE id=?",
                     (field_id,)).fetchone()
    if not f:
        raise HTTPException(404, "Field not found")
    _own(conn, f["table_id"], user)
    builder.purge_field(conn, user["id"], f["table_id"], field_id)
    return {"ok": True}


@router.get("/check-name")
def check_name(name: str, kind: str = "table", conn=Depends(get_db), user=Depends(current_user)):
    """Live feedback in the wizard: is this name OK?"""
    try:
        if kind == "table":
            internal = builder.table_internal_name(name, conn)
        else:
            internal = builder.sanitize_identifier(name, "f_")
        return {"ok": True, "internal": internal}
    except BuilderError as e:
        return {"ok": False, "error": str(e)}

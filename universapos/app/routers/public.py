"""Public shareable forms (no login): anyone with the link can submit a
record into a list that the owner has enabled.

Safety: honeypot field, per-IP rate limit, optional expiry date and optional
approval (submissions land archived; the owner restores them to approve).
"""
import datetime as dt
import json

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from ..db import atomic, get_db, shop_now
from .. import audit
from ..builder import BuilderError, coerce_value

router = APIRouter(prefix="/api/public", tags=["public"])

_RATE = {}  # ip -> [timestamps] ; simple in-memory limiter
RATE_LIMIT = 10       # submissions ...
RATE_WINDOW = 60      # ... per this many seconds


def _rate_limited(ip: str) -> bool:
    now = dt.datetime.now().timestamp()
    hits = [t for t in _RATE.get(ip, []) if now - t < RATE_WINDOW]
    if len(hits) >= RATE_LIMIT:
        _RATE[ip] = hits
        return True
    hits.append(now)
    _RATE[ip] = hits
    return False


def _form_context(conn, tname):
    row = conn.execute(
        "SELECT * FROM bb_tables WHERE tname=? AND is_archived=0",
        (tname,)).fetchone()
    if not row:
        raise HTTPException(404, "Form not found")
    cfg = json.loads(row["public_form"] or "{}")
    if not cfg.get("enabled"):
        raise HTTPException(404, "Form not found")
    if cfg.get("expires_at"):
        try:
            if cfg["expires_at"] < dt.datetime.now().strftime("%Y-%m-%d"):
                raise HTTPException(410, "This form has expired.")
        except HTTPException:
            raise
        except Exception:
            pass
    return row, cfg


@router.get("/{tname}/form")
def form_config(tname: str, conn=Depends(get_db)):
    """Public metadata for rendering the form (no login required)."""
    t, cfg = _form_context(conn, tname)
    fields = conn.execute(
        "SELECT * FROM bb_fields WHERE table_id=? AND is_archived=0 "
        "ORDER BY display_order, id", (t["id"],)).fetchall()
    by_col = {f["col_name"]: f for f in fields}
    out = []
    for col in (cfg.get("fields") or []):
        f = by_col.get(col)
        if not f:
            continue
        st = json.loads(f["settings"] or "{}")
        out.append({"col_name": f["col_name"], "name": f["name"],
                    "ftype": f["ftype"], "required": bool(st.get("required")),
                    "choices": st.get("choices") or [],
                    "target": st.get("target") if f["ftype"] == "relation" else None})
    return {"table": {"name": t["name"], "tname": t["tname"]},
            "fields": out,
            "success_msg": cfg.get("success_msg") or "Thank you! Your "
                           "submission was received."}


@router.post("/{tname}")
@atomic
def submit(tname: str, request: Request, payload: dict = Body(...),
           conn=Depends(get_db)):
    ip = request.client.host if request.client else "?"
    if _rate_limited(ip):
        raise HTTPException(429, "Too many submissions. Please wait a minute.")
    # honeypot: real users never fill this hidden input
    if payload.get("_website"):
        return {"ok": True, "message": "Thank you!"}  # silently drop bots
    t, cfg = _form_context(conn, tname)
    fields = conn.execute(
        "SELECT * FROM bb_fields WHERE table_id=? AND is_archived=0",
        (t["id"],)).fetchall()
    by_col = {f["col_name"]: dict(f) for f in fields}
    allowed = [c for c in (cfg.get("fields") or []) if c in by_col]
    if not allowed:
        raise HTTPException(400, "This form has no fields configured.")
    cols, params, vals = [], [], {}
    for col in allowed:
        f = by_col[col]
        fd = {"name": f["name"], "ftype": f["ftype"],
              "settings": json.loads(f["settings"] or "{}")}
        try:
            v = coerce_value(fd, payload.get(col))
        except BuilderError as e:
            raise HTTPException(400, str(e))
        cols.append(col)
        params.append(v)
        vals[f["name"]] = v
    collist = ",".join(f'"{c}"' for c in cols)
    ph = ",".join("?" * len(cols))
    archived = 1 if cfg.get("require_approval") else 0
    conn.execute(
        f'INSERT INTO "{t["tname"]}"({collist}, created_at, updated_at, '
        f'created_by, is_archived) VALUES({ph},?,?,NULL,?)',
        (*params, shop_now(), shop_now(), archived))
    audit.log(conn, None, "public_form", t["tname"], None,
              {"ip": ip, "values": vals,
               "approval": bool(cfg.get("require_approval"))})
    return {"ok": True,
            "message": cfg.get("success_msg") or "Thank you! Your submission "
                      "was received.",
            "pending_approval": bool(cfg.get("require_approval"))}

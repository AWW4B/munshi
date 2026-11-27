"""Pairing (desktop), the few endpoints a phone calls, and the phone's screen."""
import os
from pathlib import Path

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import audit, cloud, phones
from ..db import get_db, get_setting, shop_now
from ..security import role_of
from . import ai, reports
from .deps import biz_id, current_user, owner_only

router = APIRouter(tags=["phones"])
PAGES = Path(__file__).resolve().parents[1] / "mobile"


def _local_only():
    if not os.environ.get("POS_LOCAL"):
        raise HTTPException(400, "Phones pair with a shop computer.")


# ------------------------------------------------------------ desktop (owner)
@router.get("/api/phones")
def list_phones(user=Depends(owner_only), conn=Depends(get_db)):
    _local_only()
    phones.init(conn)
    rows = conn.execute(
        "SELECT d.id, d.label, d.created_at, d.last_seen, d.revoked_at, u.username, u.display_name "
        "FROM paired_devices d LEFT JOIN users u ON u.id=d.user_id WHERE d.business_id=? ORDER BY d.created_at DESC",
        (biz_id(user),)).fetchall()
    people = conn.execute(
        "SELECT u.id, u.username, r.name AS role FROM users u JOIN roles r ON r.id=u.role_id "
        "WHERE u.business_id=? AND u.is_active=1 AND r.name<>'superadmin' ORDER BY u.id", (biz_id(user),)).fetchall()
    return {"items": [dict(r) for r in rows], "users": [dict(p) for p in people],
            "relay": phones.relay_state["connected"]}


@router.post("/api/phones/pairing")
def open_pairing(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    _local_only()
    business = biz_id(user)
    acting = conn.execute(
        "SELECT u.id, u.username FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=? AND u.business_id=? "
        "AND u.is_active=1 AND r.name<>'superadmin'", (payload.get("user_id"), business)).fetchone()
    if not acting:
        raise HTTPException(400, "Choose the user this phone will act as.")
    shop = get_setting(conn, f"tenant:{business}:shop_name", "") or "Shop"
    # Away-from-shop access needs the relay, which knows this computer by its online id.
    online = True
    try:
        cloud.ensure_registered(conn, business)
    except (cloud.Offline, cloud.Refused):
        online = False
    try:
        phones.start()
    except OSError as exc:
        raise HTTPException(500, f"The phone connection could not be opened: {exc}") from exc
    result = phones.start_pairing(business, acting["id"], shop)
    audit.log(conn, user["id"], "create", "pairing", None, {"acts_as": acting["username"]}, business_id=business)
    import segno
    import json
    code = segno.make(json.dumps(result["payload"], separators=(",", ":")), error="m")
    return {**result, "qr": code.svg_inline(scale=5, border=2), "remote": online}


@router.get("/api/phones/pairing/{pairing_id}")
def watch_pairing(pairing_id: str, user=Depends(owner_only)):
    return phones.pairing_state(pairing_id)


@router.delete("/api/phones/pairing/{pairing_id}")
def close_pairing(pairing_id: str, user=Depends(owner_only)):
    phones.cancel_pairing(pairing_id)
    return {"ok": True}


@router.post("/api/phones/{device_id}/revoke")
def revoke(device_id: str, user=Depends(owner_only), conn=Depends(get_db)):
    phones.init(conn)
    done = conn.execute("UPDATE paired_devices SET revoked_at=? WHERE id=? AND business_id=? AND revoked_at IS NULL",
                        (shop_now(), device_id, biz_id(user)))
    if not done.rowcount:
        raise HTTPException(404, "Phone not found.")
    audit.log(conn, user["id"], "revoke", "phone", None, {"device": device_id}, business_id=biz_id(user))
    return {"ok": True}


# ------------------------------------------------------------ the phone itself
def _presented(request: Request) -> str:
    if "pos_phone" not in request.scope:  # only the phone listener sets this
        raise HTTPException(404, "Not found")
    return request.scope["pos_phone"]


@router.get("/v1/hub/hello")
def hello(request: Request):
    fingerprint = _presented(request)
    device, user = phones.device_for(fingerprint) if fingerprint else (None, None)
    status = "" if not device else ("revoked" if device["revoked_at"] else ("active" if user else "paused"))
    business = ""
    if user:
        from ..db import connect
        conn = connect()
        try:
            business = get_setting(conn, f"tenant:{user['business_id']}:shop_name", "") or ""
        finally:
            conn.close()
    return {"hub_id": phones.identity()["hub_id"], "paired": bool(user), "device_status": status, "business": business,
            "relay": cloud.shop_id(device["business_id"]) if device and user else ""}


@router.post("/v1/pairing/claim")
def claim(request: Request, payload: dict = Body(...)):
    _presented(request)
    try:
        return JSONResponse(status_code=201, content=phones.claim(payload))
    except (PermissionError, ValueError, KeyError) as exc:
        return JSONResponse(status_code=403, content={"error": str(exc) or "Pairing failed."})


@router.get("/api/mobile/summary")
def summary(user=Depends(current_user), conn=Depends(get_db)):
    """The phone's glance at the shop, by role. Figures are read live and not kept."""
    from .misc import dashboard
    role, business = role_of(user), biz_id(user)
    today = dashboard(user=user, conn=conn)
    money = (get_setting(conn, f"tenant:{business}:currency", "") or get_setting(conn, "currency", "Rs.")).strip()
    result = {"shop": get_setting(conn, f"tenant:{business}:shop_name", "") or "Shop", "user": user["username"],
              "role": role, "currency": money,
              "low_stock": [{"name": p["name"], "qty": p["stock_qty"]} for p in today["low_stock"]]}
    if role in ("owner", "superadmin"):
        day = shop_now()[:10]
        figures = reports.summary(from_d=day, to_d=day, user=user, conn=conn)
        result.update(sales_today=today["sales_today"], receipts_today=today["count_today"],
                      profit_today=figures["net_profit"],
                      receivables=reports.outstanding(user=user, conn=conn)["total_outstanding"])
        try:
            result["ai_cost"] = ai.ai_analytics(user=user, conn=conn)["totals"].get("cost_usd", 0)
        except HTTPException:
            pass
    else:
        mine = conn.execute(
            "SELECT COALESCE(SUM(total),0) AS t, COUNT(*) AS c FROM sales WHERE business_id=? AND user_id=? "
            "AND status IN ('completed','partial','returned') AND created_at LIKE ?",
            (business, user["id"], shop_now()[:10] + "%")).fetchone()
        result.update(my_sales_today=mine["t"], my_receipts_today=mine["c"])
    return result


@router.get("/app/{name:path}", include_in_schema=False)
def page(name: str):
    file = {"": "index.html", "app.js": "app.js", "app.css": "app.css"}.get(name)
    if not file:
        raise HTTPException(404, "Not found")
    return FileResponse(PAGES / file, headers={"Cache-Control": "no-store"})

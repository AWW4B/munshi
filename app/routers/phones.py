"""Pairing (desktop), the few endpoints a phone calls, and the phone's screen."""
import os
from pathlib import Path

import segno
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from .. import accounts, audit, cloud, pathcodes, phones, web_dashboard
from ..security import role_of, verify_password
from ..db import atomic, get_db, get_setting, shop_now
from ..security import role_of
from ..services import dashboard as dashboard_cards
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
@atomic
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


def _dashboard(conn, business: int) -> dict:
    who = web_dashboard.whose(conn, business)
    return {"on": bool(who), "username": who, "address": cloud.URL.removesuffix("/cloud") + "/signin",
            "connected": bool(phones.relay_state.get("connected"))}


@router.get("/api/web-dashboard")
def dashboard_state(user=Depends(owner_only), conn=Depends(get_db)):
    _local_only()
    return _dashboard(conn, biz_id(user))


@router.post("/api/web-dashboard")
def dashboard_on(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    """Turn it on. The Business Owner signs in on the website with the same username and password, so the password is asked."""
    _local_only()
    business = biz_id(user)
    if role_of(user) != "owner" or not conn.execute(
            "SELECT 1 FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=? AND r.name='business_owner'", (user["id"],)).fetchone():
        raise HTTPException(403, "Only the Business Owner can turn on the web dashboard.")
    if not verify_password(str(payload.get("password") or ""), user["password_hash"]):
        raise HTTPException(400, "That password is not right.")
    try:
        cloud.ensure_registered(conn, business)
    except (cloud.Offline, cloud.Refused):
        raise HTTPException(503, "The internet is needed to turn on the web dashboard. Try again when connected.")
    web_dashboard.turn_on(conn, business, user["username"], str(payload["password"]))
    audit.log(conn, user["id"], "update", "web dashboard", None, {"on": True}, business_id=business)
    conn.commit()
    accounts.push(user["id"])  # the website must know which shop this username belongs to
    phones.start_relay()
    return _dashboard(conn, business)


@router.delete("/api/web-dashboard")
def dashboard_off(user=Depends(owner_only), conn=Depends(get_db)):
    _local_only()
    business = biz_id(user)
    web_dashboard.turn_off(conn, business)
    audit.log(conn, user["id"], "update", "web dashboard", None, {"on": False}, business_id=business)
    return _dashboard(conn, business)


@router.get("/api/mobile/summary")
def summary(user=Depends(current_user), conn=Depends(get_db)):
    """The phone's glance at the shop, by role. Figures are read live and not kept."""
    from .misc import dashboard_online
    business = biz_id(user)
    result = dashboard_cards.cards(conn, user, business)
    result["low_stock"] = [{"name": p["name"], "qty": p["stock_qty"]} for p in result["low_stock"]]
    result.update(shop=get_setting(conn, f"tenant:{business}:shop_name", "") or "Shop", user=user["username"],
                  currency=(get_setting(conn, f"tenant:{business}:currency", "")
                            or get_setting(conn, "currency", "Rs.")).strip())
    if role_of(user) == "owner":
        result["ai_cost"] = dashboard_online(user=user, conn=conn)["cost_usd"]
    return result


LATIN, EXT = "inter-latin.woff2", "inter-latin-ext.woff2"


@router.get("/app/{name:path}", include_in_schema=False)
def page(name: str):
    file = {"": "index.html", "app.js": "app.js", "app.css": "app.css", f"fonts/{LATIN}": f"fonts/{LATIN}",
            f"fonts/{EXT}": f"fonts/{EXT}"}.get(name)
    if not file:
        raise HTTPException(404, "Not found")
    if file == "app.js":
        script = pathcodes.encode_script((PAGES / file).read_text(encoding="utf-8"))
        return Response(script, media_type="text/javascript", headers={"Cache-Control": "no-store"})
    return FileResponse(PAGES / file, headers={"Cache-Control": "no-store" if not file.startswith("fonts/") else "public, max-age=31536000, immutable"})

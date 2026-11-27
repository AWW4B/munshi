"""Assistant access: who in this shop has it, and the business the shop belongs to."""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import agent_access, audit, cloud
from ..db import get_db
from ..security import role_of
from .ai import LOCAL_STATES, _local
from .deps import biz_id, current_user, owner_only

router = APIRouter(prefix="/api/ai", tags=["assistant access"])


def _shop_computer():
    if not _local():
        raise HTTPException(400, "This is managed on a shop computer.")


@router.get("/team", dependencies=[Depends(_shop_computer)])
def team(user=Depends(current_user), conn=Depends(get_db)):
    if role_of(user) == "cashier":
        raise HTTPException(403, "Ask your manager or the shop owner.")
    return {"mine": agent_access.allowed(conn, user), "people": agent_access.team(conn, user),
            "state": cloud.known_state(conn, biz_id(user))}


@router.post("/team", dependencies=[Depends(_shop_computer)])
def change_team(payload: dict = Body(...), user=Depends(current_user), conn=Depends(get_db)):
    try:
        name = agent_access.change(conn, user, int(payload.get("user_id") or 0), bool(payload.get("allow")))
    except (PermissionError, ValueError) as exc:
        raise HTTPException(403, str(exc))
    audit.log(conn, user["id"], "update", "assistant access", None,
              {"user": name, "allowed": bool(payload.get("allow"))}, business_id=biz_id(user))
    return {"ok": True}


def _online(call):
    try:
        return call()
    except cloud.Offline:
        raise HTTPException(503, LOCAL_STATES["offline"])
    except cloud.Refused as exc:
        raise HTTPException(409, str(exc))


@router.get("/business", dependencies=[Depends(_shop_computer)])
def business(user=Depends(owner_only), conn=Depends(get_db)):
    """The business, its shops and its bill. A shop that never asked for access is not online yet."""
    if not cloud.token(conn, biz_id(user)):
        return {"registered": False}
    result = _online(lambda: cloud.business(conn, biz_id(user)))
    cloud.remember_state(conn, biz_id(user), result["state"])
    return {"registered": True, **result}


@router.post("/business/invite", dependencies=[Depends(_shop_computer)])
def invite(user=Depends(owner_only), conn=Depends(get_db)):
    return _online(lambda: cloud.business(conn, biz_id(user), "/invite", {}))


@router.post("/business/join", dependencies=[Depends(_shop_computer)])
def join(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    code = str(payload.get("code") or "").strip()[:20]
    if not code:
        raise HTTPException(400, "Enter the code from the business owner.")
    result = _online(lambda: cloud.business(conn, biz_id(user), "/join", {"code": code}))
    audit.log(conn, user["id"], "update", "assistant access", None, {"joined_business": result["name"]},
              business_id=biz_id(user))
    return result


@router.post("/business/shops/{shop_id}", dependencies=[Depends(_shop_computer)])
def allow_shop(shop_id: str, payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    if not shop_id.replace("_", "").isalnum():
        raise HTTPException(404, "Shop not found.")
    result = _online(lambda: cloud.business(conn, biz_id(user), f"/shops/{shop_id}",
                                            {"allowed": bool(payload.get("allowed"))}))
    audit.log(conn, user["id"], "update", "assistant access", None,
              {"shop": shop_id, "allowed": bool(payload.get("allowed"))}, business_id=biz_id(user))
    return result

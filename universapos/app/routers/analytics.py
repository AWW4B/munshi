"""Analytics, for the Owner only: forecasts, restock advice, margins and their settings."""
import datetime as dt

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import audit
from ..db import get_db, shop_now
from ..services import analytics
from ..services.money import number
from ..services.operations import savepoint
from .deps import biz_id, owner_only

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
LIMITS = {"lead_days": (0, 180), "safety_days": (0, 90), "cover_days": (1, 180), "min_weeks": (4, 25), "low_margin": (0, 90)}


def _whole(value, label, low, high) -> int:
    n = number(value, label, default=None)
    if n != int(n) or not low <= n <= high:
        raise HTTPException(400, f"{label} must be a whole number from {low} to {high}.")
    return int(n)


@router.get("/settings")
def get_settings(user=Depends(owner_only), conn=Depends(get_db)):
    return analytics.settings(conn, biz_id(user))


@router.post("/settings")
def set_settings(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    business = biz_id(user)
    values = analytics.settings(conn, business)
    for key, (low, high) in LIMITS.items():
        if key in payload:
            values[key] = _whole(payload[key], key.replace("_", " ").capitalize(), low, high)
    if "product_id" in payload:  # one product's own lead time; empty goes back to the shop's
        row = conn.execute("SELECT id FROM products WHERE id=? AND business_id=?", (payload["product_id"], business)).fetchone()
        if not row:
            raise HTTPException(404, "Product not found.")
        lead = dict(values["lead"])
        if payload.get("product_lead") in (None, ""):
            lead.pop(str(row["id"]), None)
        else:
            lead[str(row["id"])] = _whole(payload["product_lead"], "Lead time", 0, 180)
        values["lead"] = lead
    saved = analytics.save_settings(conn, business, values)
    audit.log(conn, user["id"], "update", "analytics settings", None, values, business_id=business)
    return saved


@router.get("/forecast")
def forecast(user=Depends(owner_only), conn=Depends(get_db)):
    with savepoint(conn):
        return analytics.forecasts(conn, biz_id(user))


@router.get("/forecast/{product_id}")
def forecast_history(product_id: int, user=Depends(owner_only), conn=Depends(get_db)):
    return {"items": analytics.past_forecasts(conn, biz_id(user), product_id)}


@router.get("/restock")
def restock(user=Depends(owner_only), conn=Depends(get_db)):
    with savepoint(conn):
        return {"items": analytics.restock(conn, biz_id(user))}


@router.get("/margins")
def margins(from_d: str = "", to_d: str = "", category_id: int = 0, user=Depends(owner_only), conn=Depends(get_db)):
    today = dt.date.fromisoformat(shop_now()[:10])
    try:
        end = dt.date.fromisoformat(to_d) if to_d else today
        start = dt.date.fromisoformat(from_d) if from_d else end - dt.timedelta(days=29)
    except ValueError:
        raise HTTPException(400, "Dates must look like YYYY-MM-DD.")
    if start > end or (end - start).days > 1100:
        raise HTTPException(400, "Choose a period that starts before it ends and is under three years.")
    return analytics.margins(conn, biz_id(user), start.isoformat(), end.isoformat(), category_id or None)

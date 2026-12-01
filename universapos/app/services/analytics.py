"""Owner analytics (feature list A25): simple statistics on this computer. No model, no network, nothing ordered or changed.

Demand is what left the shop each day: sales less returns, voided sales ignored. A day that began and ended with no
stock and sold nothing says nothing about demand, so it is left out.
"""
import datetime as dt
import json
import time
from collections import defaultdict

from ..db import atomic, get_setting, set_setting, shop_now

DEFAULTS = {"lead_days": 7, "safety_days": 3, "cover_days": 14, "min_weeks": 8, "low_margin": 10, "lead": {}}
HISTORY_DAYS = 180
HOLDOUT = 14
SOLD = "s.status IN ('completed','partial','returned')"


# ---------------------------------------------------------------- settings
def settings(conn, business: int) -> dict:
    try:
        saved = json.loads(get_setting(conn, f"tenant:{business}:analytics", "") or "{}")
    except ValueError:
        saved = {}
    return {**DEFAULTS, **saved}


def save_settings(conn, business: int, values: dict) -> dict:
    set_setting(conn, f"tenant:{business}:analytics", json.dumps(values))
    return settings(conn, business)


# ---------------------------------------------------------------- forecasting methods
# Each takes [(date, quantity)] in date order and returns "expected quantity on a given date".
def _mean(history):
    rate = sum(q for _, q in history) / len(history)
    return lambda day: rate


def _recent(history):
    return _mean(history[-28:])


def _smoothed(alpha):
    def fit(history):
        level = history[0][1]
        for _, q in history[1:]:
            level += alpha * (q - level)
        return lambda day: level
    return fit


def _weekday(history):
    by_day = defaultdict(list)
    for day, q in history[-56:]:
        by_day[day.weekday()].append(q)
    fallback = _recent(history)
    return lambda day: sum(by_day[day.weekday()]) / len(by_day[day.weekday()]) if by_day[day.weekday()] else fallback(day)


def _intermittent(history):
    """Croston with the Syntetos-Boylan correction, for things that sell now and then."""
    alpha, size, gap, since = 0.1, None, None, 0
    for _, q in history:
        since += 1
        if q > 0:
            size = q if size is None else size + alpha * (q - size)
            gap = since if gap is None else gap + alpha * (since - gap)
            since = 0
    rate = 0 if size is None else (1 - alpha / 2) * size / gap
    return lambda day: rate


METHODS = {"plain average": _mean, "average of the last 4 weeks": _recent, "smoothed, slow": _smoothed(0.1),
           "smoothed, quick": _smoothed(0.3), "day of the week": _weekday}


def _error(fit, history):
    """Backtest: fit without the last two weeks, compare with them. Weighted absolute percentage error."""
    train, test = history[:-HOLDOUT], history[-HOLDOUT:]
    model = fit(train)
    sold = sum(q for _, q in test)
    off = sum(abs(q - model(day)) for day, q in test)
    return off / sold if sold else off / len(test)


def forecast(history: list, min_days: int, today: dt.date) -> dict:
    """history: [(date, quantity)] without stock-out days."""
    selling = sum(q > 0 for _, q in history)
    base = {"days_of_history": len(history), "days_with_sales": selling,
            "from": history[0][0].isoformat() if history else None,
            "to": history[-1][0].isoformat() if history else None}
    ahead = [today + dt.timedelta(days=i) for i in range(30)]
    if not selling:
        return {**base, "limited": True, "reason": "No sales yet.", "method": "none", "error": None, "next7": None, "next30": None}
    if len(history) < max(min_days, HOLDOUT * 2) or selling < 5:
        name, error, limited = "plain average", None, True
        reason = f"Only {len(history)} days of history with {selling} selling days; {min_days} days and 5 selling days are needed."
    else:
        candidates = dict(METHODS)
        if selling < len(history) / 2:
            candidates["occasional seller (Croston/SBA)"] = _intermittent
        scores = {name: _error(fit, history) for name, fit in candidates.items()}
        name = min(scores, key=lambda n: (scores[n], n != "plain average"))
        error, limited, reason = scores[name], False, ""
    model = (METHODS.get(name) or _intermittent)(history)
    values = [max(0.0, model(day)) for day in ahead]
    return {**base, "limited": limited, "reason": reason, "method": name,
            "error": None if error is None else round(error * 100), "next7": round(sum(values[:7]), 1),
            "next30": round(sum(values), 1)}


# ---------------------------------------------------------------- the shop's data
def _day(text: str) -> dt.date:
    return dt.date.fromisoformat(str(text)[:10])


def histories(conn, business: int, today: dt.date, products: list) -> dict:
    """{product id: [(date, quantity)]} up to yesterday, from first sale or stock record, stock-out days removed."""
    since = (today - dt.timedelta(days=HISTORY_DAYS)).isoformat()
    sold, moved = defaultdict(float), defaultdict(float)
    for r in conn.execute(
            f"SELECT si.product_id p, SUBSTR(s.created_at,1,10) d, SUM(si.qty) q FROM sale_items si JOIN sales s ON s.id=si.sale_id "
            f"WHERE s.business_id=? AND {SOLD} AND s.created_at>=? GROUP BY si.product_id, SUBSTR(s.created_at,1,10)",
            (business, since)):
        sold[r["p"], r["d"]] = r["q"] or 0
    for r in conn.execute(
            "SELECT m.product_id p, SUBSTR(m.created_at,1,10) d, SUM(m.qty) q FROM stock_movements m JOIN products p ON p.id=m.product_id "
            "WHERE p.business_id=? AND m.created_at>=? GROUP BY m.product_id, SUBSTR(m.created_at,1,10)", (business, since)):
        moved[r["p"], r["d"]] = r["q"] or 0
    first = {}
    for key in list(sold) + list(moved):
        first[key[0]] = min(first.get(key[0], key[1]), key[1])
    result = {}
    for product in products:
        pid = product["id"]
        if pid not in first:
            result[pid] = []
            continue
        start, day = _day(first[pid]), today
        stock = (product["stock_qty"] or 0) - moved.get((pid, today.isoformat()), 0)  # at the start of today
        rows = []
        while (day := day - dt.timedelta(days=1)) >= start:
            end = stock
            stock = end - moved.get((pid, day.isoformat()), 0)
            quantity = max(0.0, sold.get((pid, day.isoformat()), 0))
            if quantity or stock > 0 or end > 0:
                rows.append((day, quantity))
        result[pid] = rows[::-1]
    return result


def version(conn, business: int) -> str:
    """Changes whenever sales, stock or the settings do."""
    sales = conn.execute("SELECT COALESCE(MAX(id),0) m, COUNT(*) c FROM sales WHERE business_id=? AND status<>'voided'",
                         (business,)).fetchone()
    moves = conn.execute("SELECT COALESCE(MAX(m.id),0) x FROM stock_movements m JOIN products p ON p.id=m.product_id "
                         "WHERE p.business_id=?", (business,)).fetchone()
    count = conn.execute("SELECT COUNT(*) c FROM products WHERE business_id=? AND is_archived=0", (business,)).fetchone()
    return f"{sales['m']}.{sales['c']}.{moves['x']}.{count['c']}.{settings(conn, business)['min_weeks']}"


@atomic
def forecasts(conn, business: int) -> dict:
    """Every active product's forecast. Stored per day with the data it came from; recomputed only when that changed."""
    today, mark = _day(shop_now()), version(conn, business)
    products = [dict(r) for r in conn.execute(
        "SELECT id, name, stock_qty, min_stock FROM products WHERE business_id=? AND is_archived=0 ORDER BY name", (business,))]
    stored = {r["product_id"]: r for r in conn.execute(
        "SELECT product_id, result, version, made_at FROM analytics_forecasts WHERE business_id=? AND from_date=?",
        (business, today.isoformat()))}
    stale = [p for p in products if p["id"] not in stored or stored[p["id"]]["version"] != mark]
    started = time.perf_counter()
    made = shop_now()
    if stale:
        past = histories(conn, business, today, stale)
        min_days = settings(conn, business)["min_weeks"] * 7
        for p in stale:
            result = forecast(past[p["id"]], min_days, today)
            conn.execute("DELETE FROM analytics_forecasts WHERE business_id=? AND product_id=? AND from_date=?",
                         (business, p["id"], today.isoformat()))
            conn.execute("INSERT INTO analytics_forecasts(business_id, product_id, from_date, version, made_at, result) "
                         "VALUES(?,?,?,?,?,?)", (business, p["id"], today.isoformat(), mark, made, json.dumps(result)))
            stored[p["id"]] = {"result": json.dumps(result), "made_at": made}
    return {"from": today.isoformat(), "computed_now": len(stale), "seconds": round(time.perf_counter() - started, 3),
            "items": [{**p, **json.loads(stored[p["id"]]["result"]), "made_at": stored[p["id"]]["made_at"]} for p in products]}


def past_forecasts(conn, business: int, product: int) -> list:
    """Earlier 7-day forecasts beside what then really sold."""
    today = _day(shop_now())
    out = []
    for r in conn.execute("SELECT from_date, result FROM analytics_forecasts WHERE business_id=? AND product_id=? "
                          "AND from_date<? ORDER BY from_date DESC LIMIT 60", (business, product, today.isoformat())):
        start = _day(r["from_date"])
        end = start + dt.timedelta(days=6)
        actual = conn.execute(
            f"SELECT COALESCE(SUM(si.qty),0) q FROM sale_items si JOIN sales s ON s.id=si.sale_id WHERE s.business_id=? AND {SOLD} "
            "AND si.product_id=? AND s.created_at BETWEEN ? AND ?",
            (business, product, start.isoformat() + " 00:00:00", end.isoformat() + " 23:59:59")).fetchone()["q"]
        result = json.loads(r["result"])
        out.append({"from": start.isoformat(), "to": end.isoformat(), "expected": result["next7"], "method": result["method"],
                    "actual": actual, "finished": end < today})
    return out


def restock(conn, business: int) -> list:
    """What to reorder and why. Advice only: the Owner orders through Orders."""
    rules = settings(conn, business)
    on_order = {r["p"]: r["q"] for r in conn.execute(
        "SELECT i.product_id p, SUM(i.qty-i.received) q FROM purchase_order_items i JOIN purchase_orders o ON o.id=i.order_id "
        "WHERE o.business_id=? AND o.status IN ('open','partial') GROUP BY i.product_id", (business,))}
    out = []
    for p in forecasts(conn, business)["items"]:
        stock, coming = p["stock_qty"] or 0, on_order.get(p["id"], 0)
        lead = int(rules["lead"].get(str(p["id"]), rules["lead_days"]))
        daily = None if p["next30"] is None else p["next30"] / 30
        if p["limited"] or daily is None:
            if not p["min_stock"]:
                continue  # nothing to go on: no reliable history and no alert level set
            basis, point = "rule", p["min_stock"]
            target = 2 * p["min_stock"]
        else:
            basis, point = "forecast", daily * (lead + rules["safety_days"])
            target = daily * (lead + rules["cover_days"] + rules["safety_days"])
        if stock + coming > point:
            continue
        suggest = max(0, -int(-(target - stock - coming) // 1))  # rounded up to whole units
        if suggest:
            out.append({"id": p["id"], "name": p["name"], "stock": stock, "on_order": coming,
                        "daily": None if daily is None else round(daily, 2), "lead_days": lead,
                        "safety_days": rules["safety_days"], "cover_days": rules["cover_days"],
                        "reorder_point": round(point, 1), "suggest": suggest, "basis": basis, "reason": p["reason"]})
    return sorted(out, key=lambda r: (r["stock"] + r["on_order"]) / (r["reorder_point"] or 1))


def margins(conn, business: int, start: str, end: str, category: int | None = None) -> dict:
    """Margin at today's prices and costs, and what was really earned in the period against the period before it.
    Earnings use the same lines and formula as the profit report: total less tax, less the cost recorded at sale."""
    rules = settings(conn, business)
    first, last = _day(start), _day(end)
    length = (last - first).days + 1
    before = (first - dt.timedelta(days=length), first - dt.timedelta(days=1))

    def earned(a, b):
        return {r["p"]: (r["revenue"], r["cost"]) for r in conn.execute(
            f"SELECT si.product_id p, COALESCE(SUM(si.total - COALESCE(si.tax,0)),0) revenue, "
            f"COALESCE(SUM(si.qty * COALESCE(si.unit_cost,pr.cost_price,0)),0) cost FROM sale_items si "
            f"JOIN sales s ON s.id=si.sale_id LEFT JOIN products pr ON pr.id=si.product_id "
            f"WHERE s.business_id=? AND {SOLD} AND s.created_at BETWEEN ? AND ? GROUP BY si.product_id",
            (business, a.isoformat() + " 00:00:00", b.isoformat() + " 23:59:59"))}

    percent = lambda price, cost: round((price - cost) / price * 100, 1) if price else None  # noqa: E731
    now, then = earned(first, last), earned(*before)
    where, args = "business_id=? AND is_archived=0", [business]
    if category:
        where += " AND category_id=?"
        args.append(category)
    items = []
    for p in conn.execute(f"SELECT id, name, cost_price, sale_price FROM products WHERE {where} ORDER BY name", args):
        revenue, cost = now.get(p["id"], (0, 0))
        margin = percent(p["sale_price"] or 0, p["cost_price"] or 0)
        sold, earlier = percent(revenue, cost), percent(*then.get(p["id"], (0, 0)))
        flags = []
        if margin is not None and margin < 0:
            flags.append("selling below cost")
        elif margin is not None and margin < rules["low_margin"]:
            flags.append("low margin")
        if sold is not None and earlier is not None and abs(sold - earlier) >= 5:
            flags.append("margin fell" if sold < earlier else "margin rose")
        items.append({"id": p["id"], "name": p["name"], "cost": p["cost_price"], "price": p["sale_price"], "margin": margin,
                      "revenue": round(revenue, 2), "profit": round(revenue - cost, 2), "period_margin": sold,
                      "previous_margin": earlier, "flags": flags})
    items.sort(key=lambda r: (not r["flags"], r["margin"] if r["margin"] is not None else 101))
    return {"from": first.isoformat(), "to": last.isoformat(), "previous_from": before[0].isoformat(),
            "previous_to": before[1].isoformat(), "low_margin": rules["low_margin"], "items": items}

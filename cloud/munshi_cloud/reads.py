"""Live reads for the shop screens.

Two halves, both pure (no I/O) so they are easy to test:
  - spec builders: the structured queries the cloud asks the shop agent. Each one passes protocol.validate_spec.
  - shapers: turn the agent's rows into exactly the JSON shapes the screens read (docs/blueprint/03 section 2.2).

These reads are not questions: they do not touch query_log and do not count toward the owner's monthly quota.
"""

from __future__ import annotations

import os
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import catalogue
from .shopdata import ENTRY_LABELS, customer_key

TODAY = {"relative": "today", "offset_days": 0}


def _days_ago(n: int) -> dict:
    return {"relative": "today", "offset_days": -n}


def shop_today(tz_name: str | None = None) -> date:
    name = tz_name or os.environ.get("MUNSHI_TIMEZONE", "Asia/Karachi")
    try:
        return datetime.now(ZoneInfo(name)).date()
    except ZoneInfoNotFoundError:  # the tzdata package is missing: fall back to the server's own date
        return date.today()


def rows_as_dicts(result: dict) -> list[dict]:
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def num(value) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


# ---------------------------------------------------------------------------- spec builders


def spec_customers() -> dict:
    return {"dataset": "customer_balances", "select": [{"column": c} for c in ("customer_name", "phone", "balance_due", "credit_limit", "due_0_30", "due_31_60", "due_over_60", "last_sale_date")],
            "filters": [], "order_by": [{"field": "balance_due", "dir": "desc"}], "limit": 500}


def spec_ledger(name: str) -> dict:
    return {"dataset": "sales", "select": [{"column": c} for c in ("order_code", "sale_date", "total", "paid", "due")],
            "filters": [{"column": "customer_name", "op": "=", "value": name[:200]}], "order_by": [{"field": "sale_date", "dir": "desc"}], "limit": 200}


def spec_stock() -> dict:
    return {"dataset": "stock", "select": [{"column": c} for c in ("product_name", "sku", "category_name", "unit_name", "quantity", "low_stock_level", "is_low_stock", "sale_price")],
            "filters": [], "order_by": [{"field": "product_name", "dir": "asc"}], "limit": 500}


def spec_expiring() -> dict:
    return {"dataset": "expiring_stock", "select": [{"column": c} for c in ("product_name", "unit_name", "purchase_reference", "expiry_date", "days_to_expiry", "quantity_left")],
            "filters": [], "order_by": [{"field": "days_to_expiry", "dir": "asc"}], "limit": 500}


def spec_sales_list() -> dict:
    return {"dataset": "sales", "select": [{"column": c} for c in ("order_code", "sale_date", "customer_name", "payment_status", "total", "paid", "due")],
            "filters": [], "order_by": [{"field": "sale_date", "dir": "desc"}], "limit": 100}


def spec_purchases_list() -> dict:
    return {"dataset": "purchases", "select": [{"column": c} for c in ("purchase_date", "supplier_name", "invoice_reference", "value", "payment_status")],
            "filters": [], "order_by": [{"field": "purchase_date", "dir": "desc"}], "limit": 100}


def spec_top_products(period: str) -> dict:
    start = {"relative": "start_of_month" if period == "this" else "start_of_last_month", "offset_days": 0}
    filters = [{"column": "sale_date", "op": ">=", "value": start}]
    if period == "last":
        filters.append({"column": "sale_date", "op": "<", "value": {"relative": "start_of_month", "offset_days": 0}})
    return {"dataset": "sale_items", "select": [{"column": "product_name"}, {"column": "line_total", "agg": "sum", "as": "sales_value"}, {"column": "quantity", "agg": "sum", "as": "quantity_sold"}],
            "filters": filters, "group_by": ["product_name"], "order_by": [{"field": "sales_value", "dir": "desc"}], "limit": 5}


def spec_daily_sales() -> dict:
    return {"dataset": "sales", "select": [{"column": "sale_date"}, {"column": "total", "agg": "sum", "as": "value"}],
            "filters": [{"column": "sale_date", "op": ">=", "value": _days_ago(13)}], "group_by": ["sale_date"],
            "order_by": [{"field": "sale_date", "dir": "asc"}], "limit": 14}


def spec_last_sold() -> dict:
    return {"dataset": "sale_items", "select": [{"column": "product_name"}, {"column": "sale_date", "agg": "max", "as": "last_sold"}],
            "filters": [{"column": "sale_date", "op": ">=", "value": _days_ago(365)}], "group_by": ["product_name"], "limit": 500}


def spec_sales_same_days_last_month(today: date) -> dict:
    """Last month's sales over the same number of days that have passed this month, so the comparison is like for like."""
    last_month_days = monthrange(*((today.replace(day=1) - timedelta(days=1)).timetuple()[:2]))[1]
    start = {"relative": "start_of_last_month", "offset_days": 0}
    end = {"relative": "start_of_last_month", "offset_days": min(today.day, last_month_days)}
    return {"dataset": "sales", "select": [{"column": "total", "agg": "sum", "as": "total_sales"}, {"column": "*", "agg": "count", "as": "number_of_sales"}],
            "filters": [{"column": "sale_date", "op": ">=", "value": start}, {"column": "sale_date", "op": "<", "value": end}], "limit": 1}


def spec_sales_on(day: date) -> dict:
    return {"dataset": "sales", "select": [{"column": c} for c in ("order_code", "sale_date", "customer_name", "payment_status", "total", "paid", "due")],
            "filters": [{"column": "sale_date", "op": "=", "value": day.isoformat()}], "order_by": [{"field": "order_code", "dir": "asc"}], "limit": 500}


def spec_purchases_on(day: date) -> dict:
    return {"dataset": "purchases", "select": [{"column": c} for c in ("purchase_date", "supplier_name", "invoice_reference", "value", "payment_status")],
            "filters": [{"column": "purchase_date", "op": "=", "value": day.isoformat()}], "order_by": [{"field": "invoice_reference", "dir": "asc"}], "limit": 500}


def spec_phone(name: str) -> dict:
    return {"dataset": "customer_balances", "select": [{"column": "customer_name"}, {"column": "phone"}, {"column": "balance_due"}],
            "filters": [{"column": "customer_name", "op": "=", "value": name[:200]}], "limit": 1}


def catalogue_spec(query_id: str) -> dict:
    return catalogue.build(query_id, {})


# ---------------------------------------------------------------------------- shapers


def customers(result: dict, limits: dict[str, float], opted_out: set[str], normalise_phone) -> list[dict]:
    out = []
    for r in rows_as_dicts(result):
        name, phone = r["customer_name"], r.get("phone") or None
        key = customer_key(name, phone)
        pos_limit = num(r.get("credit_limit"))
        override = limits.get(key)
        limit = override if override is not None else (pos_limit or None)
        owed = num(r.get("balance_due"))
        normalised = normalise_phone(phone)
        out.append({"id": key, "name": name, "phone": phone, "owed": owed, "credit_limit": limit,
                    "due_0_30": num(r.get("due_0_30")), "due_31_60": num(r.get("due_31_60")), "due_over_60": num(r.get("due_over_60")),
                    "last_sale_date": r.get("last_sale_date"), "opted_out": bool(normalised and normalised in opted_out),
                    "over_limit": bool(limit and owed > limit), "limit_source": "munshi" if override is not None else "pos", "source": "pos"})
    return out


def local_customers(entries: list[dict], limits: dict[str, float], today: date) -> list[dict]:
    """Customers built only from sales and payments recorded in Munshi, for shops with no POS link (or while it is down).
    Payments settle the oldest debt first, so what is left is aged by the date of the sale it belongs to."""
    people: dict[str, dict] = {}
    for e in sorted(entries, key=lambda e: e["confirmed_at"] or e["created_at"]):
        name = " ".join((e.get("party") or "").split())
        if not name:
            continue
        person = people.setdefault(name.lower(), {"name": name, "debts": [], "paid": 0.0, "last_sale": None})
        day = datetime.fromtimestamp(e["confirmed_at"] or e["created_at"]).date()
        if e["kind"] == "sale":
            unpaid = round(num(e["total"]) - num(e["paid"]), 2)
            if unpaid > 0:
                person["debts"].append([day, unpaid])
            person["last_sale"] = day
        elif e["kind"] == "payment_received":
            person["paid"] += num(e["total"])
    out = []
    for person in people.values():
        credit, buckets = person["paid"], [0.0, 0.0, 0.0]
        for debt in person["debts"]:
            settled = min(credit, debt[1])
            credit -= settled
            age = (today - debt[0]).days
            buckets[0 if age <= 30 else 1 if age <= 60 else 2] += debt[1] - settled
        owed = round(sum(buckets) - credit, 2)          # a payment larger than every debt leaves the customer in credit (a negative balance)
        key = customer_key(person["name"], None)
        limit = limits.get(key)
        out.append({"id": key, "name": person["name"], "phone": None, "owed": owed, "credit_limit": limit,
                    "due_0_30": round(buckets[0], 2), "due_31_60": round(buckets[1], 2), "due_over_60": round(buckets[2], 2),
                    "last_sale_date": person["last_sale"].isoformat() if person["last_sale"] else None, "opted_out": False,
                    "over_limit": bool(limit and owed > limit), "limit_source": "munshi", "source": "munshi"})
    out.sort(key=lambda c: (-c["owed"], c["name"].lower()))
    return out


def merge_customers(pos_list: list[dict], local: list[dict]) -> list[dict]:
    """The POS list, plus customers who so far exist only in Munshi's own entries."""
    known = {c["name"].lower() for c in pos_list}
    return pos_list + [c for c in local if c["name"].lower() not in known]


def name_from_key(key: str) -> str:
    return key.rsplit("|", 1)[0]


def ledger(sales: dict, entries: list[dict]) -> list[dict]:
    """Newest first, with the running balance after each row. A POS sale debits its total and credits what was paid."""
    events = []
    for r in rows_as_dicts(sales):
        total, paid, due = num(r["total"]), num(r["paid"]), num(r["due"])
        kind = "Sale on credit" if due and not paid else "Part paid sale" if due else "Sale (paid)"
        events.append({"date": r["sale_date"] or "", "kind": kind, "ref": r["order_code"], "debit": total, "credit": paid})
    for e in entries:
        day = datetime.fromtimestamp(e["confirmed_at"] or e["created_at"]).strftime("%Y-%m-%d")
        short = e["id"][-6:].upper()
        if e["kind"] == "payment_received":
            events.append({"date": day, "kind": "Payment received (Munshi)", "ref": f"M-{short}", "debit": 0.0, "credit": e["total"]})
        elif e["kind"] == "sale":
            events.append({"date": day, "kind": "Sale on credit (Munshi)" if e["on_credit"] else "Sale (Munshi)", "ref": f"M-{short}",
                           "debit": e["total"], "credit": 0.0 if e["on_credit"] else e["total"]})
    events.sort(key=lambda ev: (ev["date"], ev["ref"]))          # oldest first to accumulate
    balance = 0.0
    for ev in events:
        balance = round(balance + ev["debit"] - ev["credit"], 2)
        ev["balance"] = balance
    return events[::-1]


def stock(stock_result: dict, expiring_result: dict, pending: dict[str, float]) -> dict:
    lots: dict[str, list[dict]] = {}
    for r in rows_as_dicts(expiring_result):
        lots.setdefault(r["product_name"], []).append({"batch": r["purchase_reference"] or "-", "expiry": r["expiry_date"], "left": num(r["quantity_left"]),
                                                       "days": r["days_to_expiry"]})
    items, low = [], []
    for r in rows_as_dicts(stock_result):
        batches = sorted(lots.get(r["product_name"], []), key=lambda b: b["expiry"] or "9999")
        pid = f"{r.get('sku') or r['product_name']}|{r['unit_name']}"
        item = {"id": pid, "name": r["product_name"], "sku": r.get("sku") or "", "category": r.get("category_name") or "", "unit": r["unit_name"],
                "quantity": num(r["quantity"]), "low_stock_level": num(r["low_stock_level"]), "price": num(r["sale_price"]),
                "next_expiry": batches[0]["expiry"] if batches else None,
                "batches": [{"batch": b["batch"], "expiry": b["expiry"], "left": b["left"]} for b in batches], "pending_change": pending.get(pid, 0.0)}
        items.append(item)
        if r.get("is_low_stock"):
            low.append({"product_name": r["product_name"], "unit_name": r["unit_name"], "quantity": item["quantity"], "low_stock_level": item["low_stock_level"]})
    low.sort(key=lambda row: row["quantity"])
    expiring = [{"product_name": r["product_name"], "expiry_date": r["expiry_date"], "days_to_expiry": int(num(r["days_to_expiry"])), "quantity_left": num(r["quantity_left"])}
                for r in rows_as_dicts(expiring_result) if num(r["days_to_expiry"]) <= 30]
    return {"items": items, "low": {"rows": low}, "expiring": {"rows": expiring}}


def _sale_status(payment_status: str, paid: float, due: float) -> str:
    if due <= 0:
        return "Paid"
    return "Part paid" if paid > 0 else "On credit"


def entries(kind: str, pos_result: dict | None, cloud_rows: list[dict]) -> list[dict]:
    items = []
    if pos_result is not None and kind == "sales":
        for r in rows_as_dicts(pos_result):
            total, paid, due = num(r["total"]), num(r["paid"]), num(r["due"])
            items.append({"id": f"pos-{r['order_code']}", "date": r["sale_date"], "party": r["customer_name"] or "Walk-in customer", "detail": f"Receipt {r['order_code']}",
                          "total": total, "paid": paid, "status": _sale_status(r["payment_status"], paid, due), "by": "POS", "via": "pos"})
    if pos_result is not None and kind == "purchases":
        for r in rows_as_dicts(pos_result):
            value, status = num(r["value"]), r["payment_status"]
            items.append({"id": f"pos-{r['invoice_reference'] or r['purchase_date']}-{len(items)}", "date": r["purchase_date"], "party": r["supplier_name"] or "-",
                          "detail": f"Invoice {r['invoice_reference']}" if r["invoice_reference"] else "Purchase", "total": value, "paid": value if status == "paid" else 0.0,
                          "status": "Paid" if status == "paid" else "On credit", "by": "POS", "via": "pos"})
    for e in cloud_rows:
        lines = ", ".join(" ".join(p for p in (f"{l.get('quantity'):g}" if isinstance(l.get("quantity"), (int, float)) else "", l.get("unit", ""), l["product"]) if p) for l in e["lines"])
        label = ENTRY_LABELS.get(e["kind"], e["kind"])
        party = e["party"] or e.get("note") or label
        if e["kind"] == "payment_received" and e["party"]:
            party = f"Received from {e['party']}"
        elif e["kind"] == "payment_made" and e["party"]:
            party = f"Paid to {e['party']}"
        status = {"awaiting_approval": "Waiting for approval", "undone": "Undone", "rejected": "Rejected"}.get(e["status"])
        if status is None:
            status = _sale_status("", e["paid"], e["total"] - e["paid"]) if e["kind"] in {"sale", "purchase"} else "Recorded"
        items.append({"id": e["id"], "date": datetime.fromtimestamp(e["confirmed_at"] or e["created_at"]).strftime("%Y-%m-%d"), "party": party,
                      "detail": lines or e.get("note") or label, "total": e["total"], "paid": e["paid"], "status": status, "by": e.get("username") or "-",
                      "via": {"voice": "voice", "text": "tap", "form": "web", "import": "import", "scan": "voice"}.get(e["source"], "web")})
    items.sort(key=lambda i: i["date"] or "", reverse=True)
    return items


DAYBOOK_IN = {"sale", "payment_received"}
DAYBOOK_OUT = {"purchase", "expense", "payment_made"}


def daybook(day: date, pos_sales: dict | None, pos_purchases: dict | None, cloud_rows: list[dict]) -> dict:
    """One day's money: what came in (sales, payments received) against what went out (purchases, expenses, payments made).
    Sales count at their full value; the part still owed is reported separately so a credit sale is never mistaken for cash."""
    money_in, money_out = [], []
    for r in rows_as_dicts(pos_sales) if pos_sales else []:
        total, paid = num(r["total"]), num(r["paid"])
        money_in.append({"id": f"pos-{r['order_code']}", "kind": "sale", "party": r["customer_name"] or "", "ref": r["order_code"], "amount": total,
                         "onCredit": round(max(0.0, total - paid), 2), "via": "pos", "at": None, "note": ""})
    for r in rows_as_dicts(pos_purchases) if pos_purchases else []:
        value = num(r["value"])
        money_out.append({"id": f"pos-{r['invoice_reference'] or len(money_out)}", "kind": "purchase", "party": r["supplier_name"] or "", "ref": r["invoice_reference"] or "",
                          "amount": value, "onCredit": 0.0 if r["payment_status"] == "paid" else value, "via": "pos", "at": None, "note": ""})
    for e in cloud_rows:
        row = {"id": e["id"], "kind": e["kind"], "party": e.get("party") or "", "ref": f"M-{e['id'][-6:].upper()}", "amount": num(e["total"]),
               "onCredit": round(max(0.0, num(e["total"]) - num(e["paid"])), 2) if e["kind"] in {"sale", "purchase"} else 0.0,
               "via": "munshi", "at": e["confirmed_at"] or e["created_at"], "note": e.get("note") or ""}
        if e["kind"] in DAYBOOK_IN:
            money_in.append(row)
        elif e["kind"] in DAYBOOK_OUT:
            money_out.append(row)

    def total(rows, kinds):
        return round(sum(r["amount"] for r in rows if r["kind"] in kinds), 2)

    totals = {"sales": total(money_in, {"sale"}), "salesOnCredit": round(sum(r["onCredit"] for r in money_in if r["kind"] == "sale"), 2),
              "paymentsIn": total(money_in, {"payment_received"}), "purchases": total(money_out, {"purchase"}), "expenses": total(money_out, {"expense"}),
              "paymentsOut": total(money_out, {"payment_made"})}
    totals["in"] = round(totals["sales"] + totals["paymentsIn"], 2)
    totals["out"] = round(totals["purchases"] + totals["expenses"] + totals["paymentsOut"], 2)
    return {"date": day.isoformat(), "in": money_in, "out": money_out, "totals": totals}


def daily(result: dict, today: date) -> list[dict]:
    """The last 14 days, zero-filled so a quiet day is a short bar rather than a missing one."""
    by_day = {r["sale_date"]: num(r["value"]) for r in rows_as_dicts(result)}
    days = [today - timedelta(days=13 - i) for i in range(14)]
    return [{"date": d.isoformat(), "value": by_day.get(d.isoformat(), 0.0)} for d in days]


def slow_movers(stock_result: dict, last_sold: dict, today: date, limit: int = 8) -> list[dict]:
    last = {r["product_name"]: r["last_sold"] for r in rows_as_dicts(last_sold)}
    out = []
    for r in rows_as_dicts(stock_result):
        if num(r["quantity"]) <= 0:
            continue
        seen = last.get(r["product_name"])
        try:
            days = (today - date.fromisoformat(seen)).days if seen else 365
        except ValueError:
            days = 365
        if days >= 30:
            out.append({"name": r["product_name"], "days": days, "quantity": num(r["quantity"]), "unit": r["unit_name"]})
    out.sort(key=lambda s: -s["days"])
    return out[:limit]


def insights(*, customer_list: list[dict], expiring_rows: list[dict], low_count: int, current: float, previous: float | None, today: date) -> list[dict]:
    """Plain-language observations, computed by code. Titles are fixed English strings so the app can translate them.
    `previous` is last month's sales over the same days as this month so far, so the comparison is like for like."""
    out = []
    over = sorted((c for c in customer_list if c["over_limit"]), key=lambda c: -c["owed"])
    if over:
        out.append({"id": "over-limit", "tone": "owe", "title": "Customers are over their credit limit", "route": "customers",
                    "body": f"{len(over)} customer{'s' if len(over) != 1 else ''} owe more than their limit. The biggest is {over[0]['name']}."})
    soon = [r for r in expiring_rows if r["days_to_expiry"] <= 7]
    if soon:
        out.append({"id": "expiring-week", "tone": "warn", "title": "Stock is about to expire", "route": "stock?tab=expiring",
                    "body": f"{len(soon)} lot{'s' if len(soon) != 1 else ''} expire within a week. Sell the oldest first."})
    if low_count:
        out.append({"id": "low-stock", "tone": "warn", "title": "Some products are running low", "route": "stock",
                    "body": f"{low_count} product{'s' if low_count != 1 else ''} are at or below their alert level."})
    if previous:
        change = current / previous - 1
        if abs(change) >= 0.15:
            out.append({"id": "same-days", "tone": "ok" if change > 0 else "warn", "route": "reports",
                        "title": "Sales are higher than the same days last month" if change > 0 else "Sales are lower than the same days last month",
                        "body": f"So far this month you have sold about {abs(round(change * 100))}% {'more' if change > 0 else 'less'} than over the same days last month."})
    return out

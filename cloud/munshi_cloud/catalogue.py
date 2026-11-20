"""Vetted, parameterised queries (FR-QI-01) and a deterministic matcher for common questions.

Most owner questions are one of a handful of shapes. Matching them here, without a
model, is faster, cheaper and fully predictable; the LLM planner is only consulted
when nothing here fits.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from munshi_protocol import SpecError

from .numbers import parse_amount

TODAY = {"relative": "today", "offset_days": 0}
YESTERDAY = {"relative": "yesterday", "offset_days": 0}
MONTH_START = {"relative": "start_of_month", "offset_days": 0}
LAST_MONTH_START = {"relative": "start_of_last_month", "offset_days": 0}
LAST_30_DAYS = {"relative": "today", "offset_days": -30}


@dataclass(frozen=True)
class CatalogueQuery:
    id: str
    description: str
    params: tuple[str, ...]
    build: Callable[..., dict]


def _sales_total(start: dict, end_exclusive: dict | None = None) -> dict:
    filters = [{"column": "sale_date", "op": ">=", "value": start}]
    if end_exclusive:
        filters.append({"column": "sale_date", "op": "<", "value": end_exclusive})
    return {
        "dataset": "sales",
        "select": [{"column": "total", "agg": "sum", "as": "total_sales"}, {"column": "*", "agg": "count", "as": "number_of_sales"}, {"column": "due", "agg": "sum", "as": "on_credit"}],
        "filters": filters,
        "limit": 1,
    }


QUERIES: dict[str, CatalogueQuery] = {
    q.id: q
    for q in (
        CatalogueQuery(
            "receivables_over",
            "Customers who owe more than an amount (PKR)",
            ("amount",),
            lambda amount: {
                "dataset": "customer_balances",
                "select": [{"column": "customer_name"}, {"column": "balance_due"}, {"column": "due_over_60"}, {"column": "phone"}],
                "filters": [{"column": "balance_due", "op": ">", "value": amount}],
                "order_by": [{"field": "balance_due", "dir": "desc"}],
                "limit": 50,
            },
        ),
        CatalogueQuery(
            "top_debtors",
            "The five customers who owe the most",
            (),
            lambda: {
                "dataset": "customer_balances",
                "select": [{"column": "customer_name"}, {"column": "balance_due"}, {"column": "last_sale_date"}],
                "filters": [{"column": "balance_due", "op": ">", "value": 0}],
                "order_by": [{"field": "balance_due", "dir": "desc"}],
                "limit": 5,
            },
        ),
        CatalogueQuery(
            "total_receivables",
            "Total amount owed by all customers",
            (),
            lambda: {
                "dataset": "customer_balances",
                "select": [{"column": "balance_due", "agg": "sum", "as": "total_owed"}, {"column": "due_over_60", "agg": "sum", "as": "owed_over_60_days"}],
                "filters": [{"column": "balance_due", "op": ">", "value": 0}],
                "limit": 1,
            },
        ),
        CatalogueQuery(
            "receivables_ageing",
            "Each customer's balance split into 0-30, 31-60 and 60+ days",
            (),
            lambda: {
                "dataset": "customer_balances",
                "select": [{"column": c} for c in ("customer_name", "balance_due", "due_0_30", "due_31_60", "due_over_60")],
                "filters": [{"column": "balance_due", "op": ">", "value": 0}],
                "order_by": [{"field": "balance_due", "dir": "desc"}],
                "limit": 50,
            },
        ),
        CatalogueQuery(
            "over_credit_limit",
            "Customers whose balance is above their credit limit",
            (),
            lambda: {
                "dataset": "customer_balances",
                "select": [{"column": "customer_name"}, {"column": "balance_due"}, {"column": "credit_limit"}],
                "filters": [{"column": "over_credit_limit", "op": "=", "value": True}],
                "order_by": [{"field": "balance_due", "dir": "desc"}],
                "limit": 50,
            },
        ),
        CatalogueQuery("sales_today", "Total sales today", (), lambda: _sales_total(TODAY)),
        CatalogueQuery("sales_yesterday", "Total sales yesterday", (), lambda: _sales_total(YESTERDAY, TODAY)),
        CatalogueQuery("sales_this_month", "Total sales this month", (), lambda: _sales_total(MONTH_START)),
        CatalogueQuery("sales_last_month", "Total sales last month", (), lambda: _sales_total(LAST_MONTH_START, MONTH_START)),
        CatalogueQuery(
            "top_products",
            "Best-selling products by value in the last 30 days",
            (),
            lambda: {
                "dataset": "sale_items",
                "select": [{"column": "product_name"}, {"column": "line_total", "agg": "sum", "as": "sales_value"}, {"column": "quantity", "agg": "sum", "as": "quantity_sold"}],
                "filters": [{"column": "sale_date", "op": ">=", "value": LAST_30_DAYS}],
                "group_by": ["product_name"],
                "order_by": [{"field": "sales_value", "dir": "desc"}],
                "limit": 5,
            },
        ),
        CatalogueQuery(
            "low_stock",
            "Products at or below their low-stock level",
            (),
            lambda: {
                "dataset": "stock",
                "select": [{"column": "product_name"}, {"column": "unit_name"}, {"column": "quantity"}, {"column": "low_stock_level"}],
                "filters": [{"column": "is_low_stock", "op": "=", "value": True}],
                "order_by": [{"field": "quantity", "dir": "asc"}],
                "limit": 50,
            },
        ),
        CatalogueQuery(
            "expiring_soon",
            "Stock lots expiring in the next 30 days (or already expired)",
            (),
            lambda: {
                "dataset": "expiring_stock",
                "select": [{"column": c} for c in ("product_name", "expiry_date", "days_to_expiry", "quantity_left")],
                "filters": [{"column": "days_to_expiry", "op": "<=", "value": 30}],
                "order_by": [{"field": "days_to_expiry", "dir": "asc"}],
                "limit": 50,
            },
        ),
        CatalogueQuery(
            "supplier_dues",
            "Suppliers the shop still owes money to",
            (),
            lambda: {
                "dataset": "supplier_balances",
                "select": [{"column": "supplier_name"}, {"column": "amount_due"}],
                "filters": [{"column": "amount_due", "op": ">", "value": 0}],
                "order_by": [{"field": "amount_due", "dir": "desc"}],
                "limit": 50,
            },
        ),
    )
}

EXAMPLES = ("Who owes me more than 50,000?", "aaj ki bikri", "Top products", "Low stock", "Expiring soon", "Udhaar ageing")

_OWE = "owe|owes|owed|owing|udhaar|udhar|udaar|dene|baqaya|baqi|receivables?"
_SALES = r"sale|sales|bikri|becha|earn\w*|income|revenue|takings|turnover|kamai|kamayi|kamaya|kamaye"

# Each rule lists word groups that must all appear as whole words. Order matters:
# specific shapes come before general ones.
_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("receivables_over", (_OWE, r"more than|over|above|greater than|zyada|ziada|upar")),
    ("over_credit_limit", (r"credit limit|had se zyada|limit se",)),
    ("receivables_ageing", (r"ageing|aging|purana udhaar|old dues|kitne din",)),
    ("total_receivables", (r"total|kul|sara|saara|kitna|how much", _OWE)),
    ("top_debtors", (r"who|kis|kaun|top|biggest|sab se zyada", _OWE)),
    ("sales_yesterday", (r"kal|yesterday", _SALES)),
    ("sales_last_month", (r"(?:last|pichle|pichhle) (?:month|mahine)", _SALES)),
    ("sales_this_month", (r"(?:this|is) (?:month|mahine)", _SALES)),
    ("sales_today", (r"today|aaj|aj", _SALES)),
    ("top_products", (r"top|best|sab se zyada|zyada", r"products?|items?|cheez\w*|bik\w*|selling|seller")),
    ("low_stock", (r"low stock|stock (?:kam|khatam)|kam stock|out of stock|reorder",)),
    ("expiring_soon", (r"expir\w*",)),
    ("supplier_dues", (r"suppliers?|payables?|company (?:ko|ke)",)),
]
_COMPILED = [(qid, [re.compile(rf"\b(?:{group})\b") for group in groups]) for qid, groups in _RULES]

_AMOUNT_AFTER = re.compile(r"\b(?:more than|over|above|greater than)\s+(?:rs\.?\s*)?(?P<amount>.+)")
_AMOUNT_BEFORE = re.compile(r"(?P<amount>[\w.,]+(?:\s+\w+)?)\s+se\s+(?:zyada|ziada|upar)\b")


def _comparator_amount(text: str) -> float | None:
    """The amount attached to the comparison ("more than 50k", "50 hazaar se zyada"), not just any number."""
    after = _AMOUNT_AFTER.search(text)
    if after and (amount := parse_amount(after.group("amount"))):
        return amount
    before = _AMOUNT_BEFORE.search(text)
    return parse_amount(before.group("amount")) if before else None


def match(question: str) -> tuple[str, dict] | None:
    """Return (query id, params) for a question the catalogue can answer, else None (the planner takes over)."""
    text = " ".join(question.lower().split())
    for query_id, patterns in _COMPILED:
        if not all(p.search(text) for p in patterns):
            continue
        if query_id == "receivables_over":
            amount = _comparator_amount(text)
            if amount is None:
                continue
            return query_id, {"amount": amount}
        return query_id, {}
    return None


def build(query_id: str, params: dict) -> dict:
    """Build a catalogue query's spec. Raises SpecError for unknown queries or missing/invalid parameters."""
    query = QUERIES.get(query_id)
    if query is None:
        raise SpecError("Unknown query.")
    values = {}
    for name in query.params:
        value = params.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise SpecError(f"Please say the {name}.")
        values[name] = value
    return query.build(**values)

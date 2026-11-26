"""Structured query spec: the only query form that crosses the network.

A spec names a dataset and columns from the catalog, plus filters, grouping,
ordering and a limit. validate_spec() returns a normalised copy or raises
SpecError (and nothing else, whatever the input); both the cloud and the agent
call it, and the agent never trusts the cloud's validation.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Callable

from .catalog import BOOL, COUNT, DATASETS, DATE, NUMBER, TEXT

PROTOCOL_VERSION = 1
MAX_LIMIT = 500
DEFAULT_LIMIT = 50
MAX_SELECT = 12
MAX_FILTERS = 10
MAX_IN_VALUES = 50
MAX_TEXT_VALUE = 200

AGGREGATES = ("sum", "avg", "min", "max", "count", "count_distinct")
OPERATORS = ("=", "!=", "<", "<=", ">", ">=", "in", "contains", "between")


def _start_of_last_month(today: date) -> date:
    return (today.replace(day=1) - timedelta(days=1)).replace(day=1)


RELATIVE_DATES: dict[str, Callable[[date], date]] = {
    "today": lambda d: d,
    "yesterday": lambda d: d - timedelta(days=1),
    "start_of_week": lambda d: d - timedelta(days=d.weekday()),
    "start_of_month": lambda d: d.replace(day=1),
    "start_of_last_month": _start_of_last_month,
    "start_of_year": lambda d: d.replace(month=1, day=1),
}

_ALIAS = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class SpecError(ValueError):
    """The spec is not allowed. The message is safe to show to the user."""


def resolve_relative_date(relative: str, offset_days: int, today: date) -> date:
    return RELATIVE_DATES[relative](today) + timedelta(days=offset_days)


def parse_version(text: str) -> tuple[int, ...]:
    """'1.2.3' -> (1, 2, 3). Raises ValueError for anything else."""
    if not isinstance(text, str) or not re.fullmatch(r"\d+(\.\d+)*", text):
        raise ValueError(f"Invalid version {text!r}")
    return tuple(int(part) for part in text.split("."))


def validate_spec(raw: Any) -> dict:
    """Return the normalised spec, including "output_types" (one per selected output)."""
    obj = _obj(raw, {"dataset", "select", "filters", "group_by", "order_by", "limit"}, "query")
    dataset = DATASETS.get(_str(obj.get("dataset"), "Unknown dataset."))
    if dataset is None:
        raise SpecError("Unknown dataset.")

    def column(name: Any):
        col = dataset.column(_str(name, f"Column not allowed on {dataset.name}."))
        if col is None:
            raise SpecError(f"Column not allowed on {dataset.name}.")
        return col

    out_select, output_types, has_aggregate = [], {}, False
    for item in _list(obj.get("select"), "select", 1, MAX_SELECT):
        item = _obj(item, {"column", "agg", "as"}, "select item")
        agg = item.get("agg")
        if agg is not None and agg not in AGGREGATES:
            raise SpecError("Aggregate not allowed.")
        if agg == "count" and item.get("column") in (None, "*"):
            col_name, col_type = "*", COUNT
        else:
            col = column(item.get("column"))
            if agg in {"sum", "avg"} and col.type != NUMBER:
                raise SpecError("Only numeric columns can be summed or averaged.")
            col_name = col.name
            col_type = COUNT if agg in {"count", "count_distinct"} else (col.unit or col.type)
        alias = item.get("as") or (f"{agg}_{col_name}" if agg else col_name).replace("*", "rows")
        if not isinstance(alias, str) or not _ALIAS.match(alias) or alias in output_types:
            raise SpecError("Invalid or duplicate output name.")
        output_types[alias] = col_type
        has_aggregate = has_aggregate or agg is not None
        out_select.append({"column": col_name, "agg": agg, "as": alias})

    out_group = [column(name).name for name in _list(obj.get("group_by", []), "group_by", 0, MAX_SELECT)]
    if has_aggregate:
        if not {s["column"] for s in out_select if s["agg"] is None} <= set(out_group):
            raise SpecError("Non-aggregated columns must be grouped.")
    else:
        out_group = []          # grouping plain columns is just a list ("what is in stock"): run it as one instead of refusing it

    out_filters = [_filter(f, column) for f in _list(obj.get("filters", []), "filters", 0, MAX_FILTERS)]

    out_order = []
    for item in _list(obj.get("order_by", []), "order_by", 0, 3):
        item = _obj(item, {"field", "dir"}, "order_by item")
        field, direction = item.get("field"), item.get("dir", "asc")
        if not isinstance(field, str) or field not in output_types:
            raise SpecError("Can only order by a selected output.")
        if direction not in ("asc", "desc"):
            raise SpecError("Order direction must be asc or desc.")
        out_order.append({"field": field, "dir": direction})

    limit = obj.get("limit", DEFAULT_LIMIT)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise SpecError(f"limit must be between 1 and {MAX_LIMIT}.")

    return {
        "dataset": dataset.name,
        "select": out_select,
        "filters": out_filters,
        "group_by": out_group,
        "order_by": out_order,
        "limit": limit,
        "output_types": list(output_types.values()),
    }


def available_spec(raw: dict, datasets: dict[str, list[str]] | None) -> bool:
    """Whether a validated spec can be answered by the connected adapter's logical fields."""
    if datasets is None:
        return True  # fixed, complete catalog agent
    spec = validate_spec(raw)
    if spec["dataset"] not in datasets:
        return False
    used = {s["column"] for s in spec["select"] if s["column"] != "*"}
    used.update(f["column"] for f in spec["filters"])
    used.update(spec["group_by"])
    return used <= set(datasets[spec["dataset"]])


def _filter(item: Any, column) -> dict:
    item = _obj(item, {"column", "op", "value"}, "filter")
    col = column(item.get("column"))
    op = item.get("op")
    if op not in OPERATORS:
        raise SpecError("Filter operator not allowed.")
    if op == "contains" and col.type != TEXT:
        raise SpecError("contains only works on text columns.")
    value = item.get("value")
    if op in ("in", "between"):
        low, high = (1, MAX_IN_VALUES) if op == "in" else (2, 2)
        value = [_value(v, col.type) for v in _list(value, f"{op} values", low, high)]
    else:
        value = _value(value, col.type)
    return {"column": col.name, "op": op, "value": value}


def _value(value: Any, col_type: str) -> Any:
    if col_type == NUMBER:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SpecError("Expected a number.")
        return value
    if col_type == BOOL:
        if not isinstance(value, bool):
            raise SpecError("Expected true or false.")
        return value
    if col_type == DATE:
        if isinstance(value, str) and _ISO_DATE.match(value):
            return value
        if isinstance(value, dict):
            value = _obj(value, {"relative", "offset_days"}, "relative date")
            relative, offset = value.get("relative"), value.get("offset_days", 0)
            if not isinstance(relative, str) or relative not in RELATIVE_DATES:
                raise SpecError("Invalid relative date.")
            if not isinstance(offset, int) or isinstance(offset, bool) or abs(offset) > 3660:
                raise SpecError("Invalid relative date offset.")
            return {"relative": relative, "offset_days": offset}
        raise SpecError("Expected a date (YYYY-MM-DD) or a relative date.")
    if not isinstance(value, str) or len(value) > MAX_TEXT_VALUE:
        raise SpecError(f"Expected text of at most {MAX_TEXT_VALUE} characters.")
    return value


def _obj(value: Any, allowed: set, name: str) -> dict:
    if not isinstance(value, dict):
        raise SpecError(f"{name} must be an object.")
    if set(value) - allowed:
        raise SpecError(f"Unexpected field in {name}.")
    return value


def _str(value: Any, message: str) -> str:
    if not isinstance(value, str):
        raise SpecError(message)
    return value


def _list(value: Any, name: str, minimum: int, maximum: int) -> list:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise SpecError(f"{name} must be a list of {minimum}-{maximum} items.")
    return value

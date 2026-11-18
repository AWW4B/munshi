"""Compile a validated spec into one parameterised SELECT over a dataset query.

The dataset query comes from derive.py, built from the shop's confirmed mapping; this wraps it with the spec's
selection, filters, grouping, ordering and limit. Identifiers come only from the catalog (already checked by
validate_spec); every user-supplied value is a bound parameter.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from munshi_protocol import resolve_relative_date, validate_spec

_AGG_SQL = {"sum": "ROUND(SUM({c}), 2)", "avg": "ROUND(AVG({c}), 2)", "min": "MIN({c})", "max": "MAX({c})", "count": "COUNT({c})", "count_distinct": "COUNT(DISTINCT {c})"}


@dataclass(frozen=True)
class CompiledQuery:
    sql: str
    params: list
    columns: list[str]
    output_types: list[str]
    limit: int


def compile_spec(raw_spec: dict, today: date, *, dataset_sql: dict[str, str]) -> CompiledQuery:
    """Raises SpecError for disallowed specs. The SQL fetches limit + 1 rows so truncation can be detected."""
    spec = validate_spec(raw_spec)
    params: list = []

    select_sql = []
    for item in spec["select"]:
        col = "*" if item["column"] == "*" else _ident(item["column"])
        expr = _AGG_SQL[item["agg"]].format(c=col) if item["agg"] else col
        select_sql.append(f"{expr} AS {_ident(item['as'])}")

    where_sql = []
    for f in spec["filters"]:
        col, op, value = _ident(f["column"]), f["op"], f["value"]
        if op == "contains":
            where_sql.append(f"{col} LIKE ? ESCAPE '\\'")
            params.append("%" + _escape_like(value) + "%")
            continue
        if op == "in":
            where_sql.append(f"{col} IN ({', '.join('?' * len(value))})")
        elif op == "between":
            where_sql.append(f"{col} BETWEEN ? AND ?")
        else:
            where_sql.append(f"{col} {op} ?")  # op is one of the validated comparison operators
            value = [value]
        params.extend(_bind(v, today) for v in value)

    sql = f"SELECT {', '.join(select_sql)} FROM ({dataset_sql[spec['dataset']]}) AS d"
    if where_sql:
        sql += " WHERE " + " AND ".join(where_sql)
    if spec["group_by"]:
        sql += " GROUP BY " + ", ".join(_ident(c) for c in spec["group_by"])
    if spec["order_by"]:
        sql += " ORDER BY " + ", ".join(f"{_ident(o['field'])} {o['dir'].upper()}" for o in spec["order_by"])
    sql += " LIMIT ?"
    params.append(spec["limit"] + 1)

    return CompiledQuery(sql, params, [s["as"] for s in spec["select"]], spec["output_types"], spec["limit"])


def _bind(value, today: date):
    if isinstance(value, dict):
        return resolve_relative_date(value["relative"], value["offset_days"], today).isoformat()
    if isinstance(value, bool):
        return int(value)
    return value


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _ident(name: str) -> str:
    # Names are already restricted to catalog entries / [a-z0-9_] aliases; quoting is belt and braces.
    return '"' + name.replace('"', "") + '"'

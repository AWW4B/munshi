"""Reviewed column mappings, with no executable SQL supplied by the user or model."""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import date
from pathlib import Path

from munshi_protocol import DATASETS, SpecError, validate_spec

from .compiler import compile_spec
from .discovery import SECRET_NAME, quote, read_schema, readonly, schema_hash
from .executor import QueryResult, QueryTimeout, _ALLOWED_FUNCTIONS

ALIASES = {
    "customer_name": ["customer_name", "client_name", "full_name", "name"],
    "balance_due": ["balance_due", "outstanding_balance", "owed_amount", "balance", "due"],
    "phone": ["phone", "mobile", "telephone"], "credit_limit": ["credit_limit", "credit_limit_amount"],
    "product_name": ["product_name", "item_name", "title", "name"],
    "quantity": ["quantity", "current_qty", "stock_qty", "qty", "on_hand"],
    "sale_price": ["sale_price", "retail_price", "price"], "sku": ["sku", "item_code", "barcode"],
    "order_code": ["order_code", "receipt_no", "invoice_no", "code"],
    "sale_date": ["sale_date", "sold_at", "created_at"], "total": ["total", "grand_total", "total_amount"],
    "paid": ["paid", "amount_paid"], "due": ["due", "amount_due"],
    "supplier_name": ["supplier_name", "vendor_name", "name"],
}
TABLE_HINTS = {
    "customer_balances": ["customer", "client", "khata"], "stock": ["stock", "inventory", "item", "product"],
    "sales": ["sales", "invoice", "order", "receipt"], "sale_items": ["line", "sale_item", "order_item"],
    "purchases": ["purchase", "procurement"], "supplier_balances": ["supplier", "vendor"],
    "expiring_stock": ["lot", "batch", "expiry"],
}


def suggest_mapping(schema: dict) -> dict:
    """Conservative offline suggestions. All suggestions require human review."""
    result = {}
    for name, dataset in DATASETS.items():
        candidates = []
        for table in schema["tables"]:
            if SECRET_NAME.search(table["name"]) or not any(h in table["name"].lower() for h in TABLE_HINTS[name]):
                continue
            available = {c["name"].lower(): c["name"] for c in table["columns"] if not SECRET_NAME.search(c["name"])}
            mapping = {}
            for col in dataset.columns:
                matches = [available[a] for a in ALIASES.get(col.name, [col.name]) if a in available]
                if matches:
                    mapping[col.name] = matches[0]
            if len(mapping) >= 2:
                candidates.append((len(mapping), table["name"], mapping))
        if candidates:
            _, table, columns = sorted(candidates, key=lambda c: (-c[0], c[1]))[0]
            result[name] = {"table": table, "columns": columns}
    return result


def validate_mapping(mapping: dict, schema: dict) -> dict:
    if not isinstance(mapping, dict) or not mapping or set(mapping) - set(DATASETS):
        raise ValueError("Map at least one supported dataset.")
    tables = {t["name"]: {c["name"] for c in t["columns"]} for t in schema["tables"]}
    clean = {}
    for name, entry in mapping.items():
        if not isinstance(entry, dict) or set(entry) != {"table", "columns"}:
            raise ValueError("A mapping must contain only a table and column mappings; SQL is not accepted.")
        table, columns = entry["table"], entry["columns"]
        if not isinstance(table, str) or table not in tables or SECRET_NAME.search(table):
            raise ValueError("Mapping uses an unknown or sensitive table.")
        if not isinstance(columns, dict) or not columns:
            raise ValueError("Map at least one column for each dataset.")
        for logical, physical in columns.items():
            if DATASETS[name].column(logical) is None or not isinstance(physical, str) or physical not in tables[table] or SECRET_NAME.search(physical):
                raise ValueError("Mapping uses an unknown or sensitive column.")
        clean[name] = {"table": table, "columns": dict(columns)}
    return clean


def load_adapter(path: str) -> dict:
    with Path(path).open(encoding="utf-8") as source:
        raw = source.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Adapter file is too large.")
    adapter = json.loads(raw)
    if not isinstance(adapter, dict) or adapter.get("version") != 1 or adapter.get("approved") is not True:
        raise ValueError("Approve and save an adapter in the local setup screen first.")
    if adapter.get("schema_hash") != schema_hash(adapter["schema"]):
        raise ValueError("Adapter schema is damaged. Review it again.")
    adapter["mapping"] = validate_mapping(adapter["mapping"], adapter["schema"])
    return adapter


class MappedExecutor:
    def __init__(self, adapter: dict, timeout_s: float = 5):
        self.adapter = json.loads(json.dumps(adapter))
        self.mapping = validate_mapping(self.adapter["mapping"], self.adapter["schema"])
        self.timeout_s = timeout_s

    def compile(self, raw: dict, today: date | None = None):
        spec = validate_spec(raw)
        entry = self.mapping.get(spec["dataset"])
        if entry is None:
            raise SpecError("This dataset has not been mapped and approved for your POS.")
        used = {s["column"] for s in spec["select"] if s["column"] != "*"}
        used.update(f["column"] for f in spec["filters"])
        used.update(spec["group_by"])
        if used - set(entry["columns"]):
            raise SpecError("These fields need a reviewed POS mapping: " + ", ".join(sorted(used - set(entry["columns"]))))
        selections = [f"{quote(entry['columns'][c])} AS {quote(c)}" for c in sorted(used)] or ["1 AS _row"]
        sql = f"SELECT {', '.join(selections)} FROM {quote(entry['table'])}"
        return compile_spec(raw, today or date.today(), dataset_sql={spec["dataset"]: sql}), entry

    def run(self, spec: dict, today: date | None = None) -> QueryResult:
        query, entry = self.compile(spec, today)
        database = self.adapter["database"]
        started = time.monotonic()
        with readonly(Path(database["path"]), database["identity"], self.timeout_s) as conn:
            if schema_hash(read_schema(conn)) != self.adapter["schema_hash"]:
                raise SpecError("POS schema changed. Inspect and approve the mapping again.")
            allowed = set(entry["columns"].values())

            def authorize(action, a, b, _db, _trigger):
                if action == sqlite3.SQLITE_SELECT:
                    return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_READ and a == entry["table"] and (b in allowed or b == ""):
                    return sqlite3.SQLITE_OK
                if action == sqlite3.SQLITE_FUNCTION and b in _ALLOWED_FUNCTIONS:
                    return sqlite3.SQLITE_OK
                return sqlite3.SQLITE_DENY

            conn.set_authorizer(authorize)
            try:
                rows = conn.execute(query.sql, query.params).fetchmany(query.limit + 1)
            except sqlite3.OperationalError as exc:
                if "interrupted" in str(exc):
                    raise QueryTimeout() from exc
                raise
        return QueryResult(query.columns, [list(r) for r in rows[:query.limit]], len(rows) > query.limit,
                           int((time.monotonic() - started) * 1000))

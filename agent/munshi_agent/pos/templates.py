"""Pre-built mappings for schemas Munshi already knows. Data, not code paths.

A template recognises a schema by the tables it has and produces a mapping for it -- with every field certain, so
the screens work the moment the database is connected. It is still a suggestion: the owner can review and change it
like any other, and it is checked against the real schema before use, so a template written for one version of a
POS cannot reach for a column another version does not have (that field is simply left out).

Adding a POS here is adding data. Nothing outside this file knows which POS a shop runs.

  munshi_default   the shop's own Munshi database (agent/munshi_agent/localdb/schema.py)
  nexopos          NexoPOS 6.x
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import profile as P


@dataclass(frozen=True)
class Template:
    name: str
    label: str
    requires: tuple[tuple[str, tuple[str, ...]], ...]          # (table, (columns it must have)) that identify the schema
    build: Callable[[dict], dict]

    def matches(self, prof: dict) -> bool:
        return all(P.table(prof, t) is not None and all(P.has_column(prof, t, c) for c in cols) for t, cols in self.requires)

    def mapping(self, prof: dict) -> dict:
        return self.build(prof)


def _fields(prof: dict, table: str, spec: dict, product_table: str | None = None) -> dict:
    """Template fields, keeping only those whose columns this version of the schema actually has."""
    out = {}
    for field_name, source in spec.items():
        owner = product_table if source.get("concept") == "product" else table
        names = list(source.get("concat", [])) + [source[k] for k in ("column", "fallback") if source.get(k)]
        if not all(P.has_column(prof, owner, n) for n in names):
            continue
        lookup = source.get("lookup")
        if lookup and not (P.has_column(prof, lookup["table"], lookup["key"]) and P.has_column(prof, lookup["table"], lookup["value"])):
            continue
        out[field_name] = {"source": source, "confidence": 1.0, "confirmed": False}
    return out


def _has(prof: dict, table: str, *columns: str) -> bool:
    return P.table(prof, table) is not None and all(P.has_column(prof, table, c) for c in columns)


# ---------------------------------------------------------------------------- the shop's own Munshi database
def _munshi_default(prof: dict) -> dict:
    confirmed = {"column": "status", "op": "eq", "values": ["confirmed"]}
    live = {"column": "deleted_at", "op": "is_null", "values": []}
    entries = lambda kind: [{"column": "kind", "op": "eq", "values": [kind]}, confirmed]  # noqa: E731
    epoch = {"date_format": "epoch"}
    return {
        "customer": {"table": "customers", "filters": [live], "fields": _fields(prof, "customers", {
            "id": {"column": "id"}, "name": {"column": "name"}, "phone": {"column": "phone"},
            "credit_limit": {"column": "credit_limit"}})},
        "product": {"table": "products", "filters": [live], "fields": _fields(prof, "products", {
            "id": {"column": "id"}, "name": {"column": "name"}, "sku": {"column": "sku"}, "category": {"column": "category"},
            "unit": {"column": "unit"}, "sale_price": {"column": "sale_price"}, "low_level": {"column": "reorder_level"},
            "alert_enabled": {"column": "track_stock"}})},
        # Stock is a ledger of movements: the quantity on hand is their sum per product.
        "stock_level": {"table": "stock_moves", "aggregate": True, "fields": _fields(prof, "stock_moves", {
            "product_ref": {"column": "product_id"}, "quantity": {"column": "quantity"},
            "unit": {"column": "unit", "concept": "product"}, "low_level": {"column": "reorder_level", "concept": "product"},
            "alert_enabled": {"column": "track_stock", "concept": "product"}, "sale_price": {"column": "sale_price", "concept": "product"},
        }, product_table="products")},
        "sale": {"table": "entries", "filters": entries("sale"), "fields": _fields(prof, "entries", {
            "id": {"column": "id"}, "date": {"column": "created_at", **epoch}, "total": {"column": "amount"},
            "customer_ref": {"column": "party_id"}, "customer_name": {"column": "party_name"}, "paid": {"column": "paid"}})},
        "sale_line": {"table": "entry_items", "fields": _fields(prof, "entry_items", {
            "sale_ref": {"column": "entry_id"}, "quantity": {"column": "quantity"}, "unit_price": {"column": "unit_price"},
            "line_total": {"column": "line_total"}, "product_ref": {"column": "product_id"}, "product_name": {"column": "product_name"}})},
        "purchase": {"table": "entries", "filters": entries("purchase"), "fields": _fields(prof, "entries", {
            "date": {"column": "created_at", **epoch}, "value": {"column": "amount"}, "supplier_name": {"column": "party_name"},
            "paid": {"column": "paid"}, "reference": {"column": "note"}})},
        "supplier": {"table": "suppliers", "filters": [live], "fields": _fields(prof, "suppliers", {"name": {"column": "name"}})},
        "expense": {"table": "entries", "filters": entries("expense"), "fields": _fields(prof, "entries", {
            "date": {"column": "created_at", **epoch}, "amount": {"column": "amount"}, "category": {"column": "party_name"},
            "note": {"column": "note"}})},
        "daybook_entry": {"table": "entries", "filters": [confirmed], "fields": _fields(prof, "entries", {
            "date": {"column": "created_at", **epoch}, "amount": {"column": "amount"}, "direction": {"column": "kind"},
            "description": {"column": "note"}})},
    }


# ---------------------------------------------------------------------------- NexoPOS 6.x
_NEXOPOS_COMPLETED = ["paid", "partially_paid", "unpaid", "refunded", "partially_refunded"]


def _nexopos(prof: dict) -> dict:
    units = {"table": "nexopos_units", "key": "id", "value": "name"}
    categories = {"table": "nexopos_products_categories", "key": "id", "value": "name"}
    out = {
        "customer": {"table": "nexopos_users", "fields": _fields(prof, "nexopos_users", {
            "id": {"column": "id"}, "name": {"concat": ["first_name", "last_name"], "fallback": "username"},
            "phone": {"column": "phone"}, "credit_limit": {"column": "credit_limit_amount"}})},
        "product": {"table": "nexopos_products", "fields": _fields(prof, "nexopos_products", {
            "id": {"column": "id"}, "name": {"column": "name"}, "sku": {"column": "sku"},
            "category": {"column": "category_id", "lookup": categories}})},
        "stock_level": {"table": "nexopos_products_unit_quantities", "fields": _fields(prof, "nexopos_products_unit_quantities", {
            "product_ref": {"column": "product_id"}, "quantity": {"column": "quantity"},
            "unit": {"column": "unit_id", "lookup": units}, "low_level": {"column": "low_quantity"},
            "alert_enabled": {"column": "stock_alert_enabled"}, "sale_price": {"column": "sale_price"}})},
        "sale": {"table": "nexopos_orders", "filters": [{"column": "payment_status", "op": "in", "values": _NEXOPOS_COMPLETED}],
                 "fields": _fields(prof, "nexopos_orders", {
                     "id": {"column": "id"}, "date": {"column": "created_at", "date_format": "iso"}, "total": {"column": "total"},
                     "customer_ref": {"column": "customer_id"}, "code": {"column": "code"}})},
        "sale_line": {"table": "nexopos_orders_products", "fields": _fields(prof, "nexopos_orders_products", {
            "sale_ref": {"column": "order_id"}, "quantity": {"column": "quantity"}, "unit_price": {"column": "unit_price"},
            "line_total": {"column": "total_price"}, "product_ref": {"column": "product_id"}, "product_name": {"column": "name"},
            "category": {"column": "product_category_id", "lookup": categories}, "unit": {"column": "unit_name"}})},
        "payment": {"table": "nexopos_orders_payments", "fields": _fields(prof, "nexopos_orders_payments", {
            "sale_ref": {"column": "order_id"}, "amount": {"column": "value"}, "date": {"column": "created_at", "date_format": "iso"}})},
    }
    # Customers are users with the customer role. Older or trimmed databases without the role tables keep every user.
    if _has(prof, "nexopos_users_roles_relations", "user_id", "role_id") and _has(prof, "nexopos_roles", "id", "namespace"):
        out["customer"]["exists"] = {"via": [{"table": "nexopos_users_roles_relations", "on": ["id", "user_id"]},
                                             {"table": "nexopos_roles", "on": ["role_id", "id"]}],
                                     "where": {"namespace": "nexopos.store.customer"}}
    # Grouped products and products without stock management carry no stock of their own.
    filters = []
    if _has(prof, "nexopos_products", "stock_management"):
        filters.append({"column": "stock_management", "op": "eq", "values": ["enabled"]})
    if _has(prof, "nexopos_products", "type"):
        filters.append({"column": "type", "op": "ne", "values": ["grouped"]})
    out["product"]["filters"] = filters
    if _has(prof, "nexopos_procurements"):
        providers = {"table": "nexopos_providers", "key": "id", "value": "first_name"}
        out["purchase"] = {"table": "nexopos_procurements", "fields": _fields(prof, "nexopos_procurements", {
            "date": {"column": "created_at", "date_format": "iso"}, "value": {"column": "value"},
            "supplier_name": {"column": "provider_id", "lookup": providers}, "reference": {"column": "invoice_reference"},
            "payment_status": {"column": "payment_status"}})}
    if _has(prof, "nexopos_providers"):
        out["supplier"] = {"table": "nexopos_providers", "fields": _fields(prof, "nexopos_providers", {
            "name": {"concat": ["first_name", "last_name"]}, "amount_due": {"column": "amount_due"},
            "amount_paid": {"column": "amount_paid"}})}
    if _has(prof, "nexopos_procurements_products"):
        out["stock_lot"] = {"table": "nexopos_procurements_products",
                            "filters": [{"column": "expiration_date", "op": "not_null", "values": []}],
                            "fields": _fields(prof, "nexopos_procurements_products", {
                                "product_name": {"column": "name"}, "expiry_date": {"column": "expiration_date", "date_format": "iso"},
                                "quantity_left": {"column": "available_quantity"}, "unit": {"column": "unit_id", "lookup": units},
                                "reference": {"column": "procurement_id",
                                              "lookup": {"table": "nexopos_procurements", "key": "id", "value": "name"}}})}
    if _has(prof, "nexopos_expenses"):
        out["expense"] = {"table": "nexopos_expenses", "fields": _fields(prof, "nexopos_expenses", {
            "date": {"column": "created_at", "date_format": "iso"}, "amount": {"column": "value"}, "category": {"column": "name"},
            "note": {"column": "description"}})}
    return out


TEMPLATES: tuple[Template, ...] = (
    Template("munshi_default", "Munshi's own shop database",
             (("entries", ("kind", "party_id", "amount", "paid", "status")), ("entry_items", ("entry_id",)),
              ("stock_moves", ("product_id", "quantity")), ("products", ("reorder_level",)), ("customers", ("credit_limit",))),
             _munshi_default),
    Template("nexopos", "NexoPOS",
             (("nexopos_orders", ("payment_status", "total")), ("nexopos_orders_products", ("order_id",))),
             _nexopos),
)

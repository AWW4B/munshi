"""The canonical things a shop's database records, whatever it calls them.

A POS calls a sale an order, an invoice, a bill or an entry; it calls a customer a client, a party or a user with a
role. Munshi's screens should not care. Each concept below is one kind of row, with the fields Munshi needs from it.
A mapping (mapping.py) says which of the shop's tables holds each concept and which columns hold each field; the
catalog datasets the screens and the assistant query (protocol/munshi_protocol/catalog.py) are then derived from the
concepts in derive.py, the same way for every POS.

`required` fields must be mapped and confirmed before anything derived from the concept is shown. An optional field
that is not mapped is simply absent, or derived from others (a line total from quantity and price, a sale's paid
amount from its payments) -- never guessed.

`synonyms` drive the name heuristics that suggest a mapping. They are lower-case word fragments; a table or column
name is split on underscores and case changes and matched against them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

NUMBER, TEXT, DATE, BOOL = "number", "text", "date", "bool"


@dataclass(frozen=True)
class Field:
    name: str
    kind: str
    required: bool
    synonyms: tuple[str, ...]
    description: str
    # The concept this field points at, for reference fields (customer_ref -> customer).
    references: str | None = None
    # Fields that may come from the referenced concept instead of this table (stock's sale price from the product).
    from_product: bool = False


@dataclass(frozen=True)
class Concept:
    name: str
    label: str
    synonyms: tuple[str, ...]
    fields: tuple[Field, ...]
    description: str
    # Concepts whose rows are often a running ledger summed per key (stock movements) rather than one row per thing.
    may_aggregate: bool = False
    datasets: tuple[str, ...] = field(default=())

    def field(self, name: str) -> Field | None:
        return next((f for f in self.fields if f.name == name), None)

    @property
    def required(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields if f.required)


F = Field
CONCEPTS: dict[str, Concept] = {c.name: c for c in (
    Concept("customer", "Customers", ("customer", "client", "party", "buyer", "user", "member", "account"), (
        F("id", TEXT, True, ("id", "no", "code", "key"), "The customer's identifier"),
        F("name", TEXT, True, ("name", "title", "full_name", "customer_name", "client_name", "party_name"), "Customer name"),
        F("phone", TEXT, False, ("phone", "mobile", "cell", "contact", "tel", "whatsapp"), "Phone number"),
        F("credit_limit", NUMBER, False, ("credit_limit", "max_credit", "limit", "credit"), "Credit (khata) limit"),
    ), "One row per customer.", datasets=("customer_balances", "sales", "sale_items")),

    Concept("product", "Products", ("product", "item", "article", "medicine", "goods", "sku", "inventory"), (
        F("id", TEXT, True, ("id", "code", "no", "key"), "The product's identifier"),
        F("name", TEXT, True, ("name", "title", "desc", "description", "product_name", "item_name"), "Product name"),
        F("sku", TEXT, False, ("sku", "barcode", "code", "ean", "upc"), "SKU or barcode"),
        F("category", TEXT, False, ("category", "group", "type", "class", "department"), "Category"),
        F("unit", TEXT, False, ("unit", "uom", "measure", "pack"), "Unit of sale"),
        F("sale_price", NUMBER, False, ("sale_price", "price", "rate", "retail", "selling", "mrp"), "Sale price per unit"),
        F("low_level", NUMBER, False, ("reorder", "low", "min_qty", "minimum", "alert", "threshold"), "Low-stock threshold"),
        F("alert_enabled", BOOL, False, ("track", "alert_enabled", "stock_alert", "manage_stock"), "Whether low stock is tracked"),
    ), "One row per product.", datasets=("stock", "sale_items")),

    Concept("stock_level", "Stock levels", ("stock", "inventory", "quantity", "quantities", "on_hand", "balance", "moves", "movement"), (
        F("product_ref", TEXT, True, ("product_id", "item_id", "item_code", "product", "item", "id", "code"), "The product this stock is for",
          references="product"),
        F("quantity", NUMBER, True, ("quantity", "qty", "on_hand", "in_hand", "stock", "balance", "available"), "Quantity on hand"),
        F("unit", TEXT, False, ("unit", "uom"), "Unit", from_product=True),
        F("low_level", NUMBER, False, ("low", "reorder", "min", "alert", "threshold"), "Low-stock threshold", from_product=True),
        F("alert_enabled", BOOL, False, ("alert", "track", "enabled"), "Whether low stock is tracked", from_product=True),
        F("sale_price", NUMBER, False, ("sale_price", "price", "rate"), "Sale price per unit", from_product=True),
    ), "Current stock per product: one row per product, or a ledger of movements summed per product.",
        may_aggregate=True, datasets=("stock",)),

    Concept("stock_lot", "Stock lots with expiry", ("lot", "batch", "procurement_products", "purchase_items", "expiry"), (
        F("product_name", TEXT, True, ("name", "product", "item", "product_name"), "Product name"),
        F("expiry_date", DATE, True, ("expir", "expiry", "best_before", "exp_date"), "Expiry date"),
        F("quantity_left", NUMBER, True, ("available", "remaining", "left", "quantity", "qty"), "Quantity remaining"),
        F("unit", TEXT, False, ("unit", "uom"), "Unit"),
        F("reference", TEXT, False, ("reference", "procurement", "purchase", "invoice", "batch", "lot"), "Purchase or lot reference"),
    ), "Purchased lots that carry an expiry date.", datasets=("expiring_stock",)),

    Concept("sale", "Sales", ("sale", "order", "invoice", "bill", "receipt", "entry", "transaction", "trx"), (
        F("id", TEXT, True, ("id", "no", "code", "number", "key"), "The sale's identifier"),
        F("date", DATE, True, ("date", "dt", "created", "at", "time", "day"), "When the sale was made"),
        F("total", NUMBER, True, ("total", "grand_total", "amount", "net", "value", "sum"), "Sale total"),
        F("customer_ref", TEXT, False, ("customer", "client", "party", "user"), "The customer it was sold to", references="customer"),
        F("customer_name", TEXT, False, ("customer_name", "party_name", "client_name"), "Customer name stored on the sale itself"),
        F("code", TEXT, False, ("code", "no", "number", "ref", "reference", "inv_no", "order_no"), "Receipt or invoice number"),
        F("paid", NUMBER, False, ("paid", "received", "amount_paid", "tendered"), "Amount received, when the sale itself records it"),
    ), "One row per sale. A row filter keeps only completed sales (not drafts, holds or voids).",
        datasets=("sales", "sale_items", "customer_balances")),

    Concept("sale_line", "Sale lines", ("line", "lines", "item", "items", "detail", "details", "orders_products", "entry_items"), (
        F("sale_ref", TEXT, True, ("sale", "order", "invoice", "entry", "bill"), "The sale this line belongs to", references="sale"),
        F("quantity", NUMBER, True, ("quantity", "qty", "count", "units"), "Quantity sold"),
        F("unit_price", NUMBER, False, ("unit_price", "rate", "price"), "Price per unit"),
        F("line_total", NUMBER, False, ("line_total", "total", "amount", "total_price", "value"), "Line total"),
        F("product_ref", TEXT, False, ("product", "item"), "The product sold", references="product"),
        F("product_name", TEXT, False, ("name", "product_name", "item_name", "description"), "Product name stored on the line"),
        F("category", TEXT, False, ("category", "group"), "Category stored on the line"),
        F("unit", TEXT, False, ("unit", "uom"), "Unit stored on the line"),
    ), "One row per product line of a sale.", datasets=("sale_items",)),

    Concept("payment", "Payments received", ("payment", "payments", "receipt", "receipts", "received", "collection", "tender"), (
        F("sale_ref", TEXT, True, ("sale", "order", "invoice", "bill", "entry"), "The sale the payment is against", references="sale"),
        F("amount", NUMBER, True, ("amount", "value", "received", "paid", "sum"), "Amount received"),
        F("date", DATE, False, ("date", "dt", "created", "at"), "When it was received"),
    ), "One row per payment received against a sale.", datasets=("sales", "customer_balances")),

    Concept("purchase", "Purchases", ("purchase", "procurement", "grn", "buying", "inward", "entry"), (
        F("date", DATE, True, ("date", "dt", "created", "at"), "When the purchase was made"),
        F("value", NUMBER, True, ("value", "total", "amount", "cost"), "Purchase value"),
        F("supplier_name", TEXT, False, ("supplier", "provider", "vendor", "party"), "Supplier"),
        F("reference", TEXT, False, ("reference", "invoice", "bill", "ref", "code", "no"), "Supplier invoice reference"),
        F("paid", NUMBER, False, ("paid", "amount_paid"), "Amount paid against it"),
        F("payment_status", TEXT, False, ("payment_status", "status"), "Paid or unpaid, when the POS records it"),
    ), "One row per purchase from a supplier.", datasets=("purchases", "supplier_balances")),

    Concept("supplier", "Suppliers", ("supplier", "provider", "vendor", "distributor"), (
        F("name", TEXT, True, ("name", "title", "supplier_name"), "Supplier name"),
        F("amount_due", NUMBER, False, ("amount_due", "due", "balance", "payable"), "Amount owed to the supplier"),
        F("amount_paid", NUMBER, False, ("amount_paid", "paid"), "Amount paid to the supplier"),
    ), "One row per supplier.", datasets=("supplier_balances",)),

    Concept("expense", "Expenses", ("expense", "expenses", "cost", "costs", "spending", "kharcha", "entry"), (
        F("date", DATE, True, ("date", "dt", "created", "at"), "When it was spent"),
        F("amount", NUMBER, True, ("amount", "amt", "value", "total"), "Amount"),
        F("category", TEXT, False, ("category", "head", "name", "type", "party_name"), "What it was for"),
        F("note", TEXT, False, ("note", "remarks", "description", "detail", "memo"), "Note"),
    ), "One row per expense.", datasets=("expenses",)),

    Concept("daybook_entry", "Day book", ("daybook", "cashbook", "cash_book", "ledger", "journal", "khata"), (
        F("date", DATE, True, ("date", "dt", "created", "at"), "When"),
        F("amount", NUMBER, True, ("amount", "value", "total"), "Amount"),
        F("direction", TEXT, False, ("direction", "type", "kind", "dr_cr", "in_out"), "Money in or out"),
        F("description", TEXT, False, ("description", "note", "narration", "remarks", "detail"), "What it was"),
    ), "One row per cash-book entry, when the POS keeps one.", datasets=("daybook_entries",)),
)}


def concepts_for_dataset(dataset: str) -> tuple[str, ...]:
    """Which concepts a catalog dataset is derived from."""
    return tuple(c.name for c in CONCEPTS.values() if dataset in c.datasets)

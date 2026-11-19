"""Logical datasets the cloud may ask a shop agent about.

This is the allowlist shared by the cloud (to validate and to prompt the model) and
the agent (to validate again before compiling). Physical SQL lives only in the agent.
Changing a dataset or column is a protocol change: bump CATALOG_VERSION.

Version 2 added `expenses` and `daybook_entries`, and moved the physical SQL from a hand-written NexoPOS query per
dataset to SQL derived from the shop's confirmed schema mapping (agent/munshi_agent/pos/derive.py), so these names
mean the same thing whatever POS the shop runs.
"""

from __future__ import annotations

from dataclasses import dataclass

CATALOG_VERSION = 2

TEXT, NUMBER, DATE, BOOL = "text", "number", "date", "bool"
# Display units for numbers, so clients never guess from column names.
PKR, COUNT, DAYS = "pkr", "count", "days"


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    description: str
    unit: str | None = None


@dataclass(frozen=True)
class Dataset:
    name: str
    description: str
    columns: tuple[Column, ...]

    def column(self, name: str) -> Column | None:
        return next((c for c in self.columns if c.name == name), None)


DATASETS: dict[str, Dataset] = {
    d.name: d
    for d in (
        Dataset(
            "sales",
            "One row per completed sale (cash or credit). Excludes held and voided orders.",
            (
                Column("order_code", TEXT, "Receipt / order number"),
                Column("sale_date", DATE, "Date of the sale"),
                Column("customer_name", TEXT, "Customer the sale was made to"),
                Column("payment_status", TEXT, "paid, partially_paid, unpaid, refunded or partially_refunded"),
                Column("total", NUMBER, "Sale total in PKR", PKR),
                Column("paid", NUMBER, "Amount received against this sale in PKR", PKR),
                Column("due", NUMBER, "Amount still owed on this sale in PKR", PKR),
                Column("days_outstanding", NUMBER, "Days since the sale", DAYS),
            ),
        ),
        Dataset(
            "sale_items",
            "One row per product line on a completed sale.",
            (
                Column("sale_date", DATE, "Date of the sale"),
                Column("order_code", TEXT, "Receipt / order number"),
                Column("customer_name", TEXT, "Customer the sale was made to"),
                Column("product_name", TEXT, "Product sold"),
                Column("category_name", TEXT, "Product category"),
                Column("unit_name", TEXT, "Unit sold (piece, carton, ...)"),
                Column("quantity", NUMBER, "Quantity sold in that unit", COUNT),
                Column("unit_price", NUMBER, "Price per unit in PKR", PKR),
                Column("line_total", NUMBER, "Line total in PKR", PKR),
            ),
        ),
        Dataset(
            "customer_balances",
            "One row per customer with their running credit (khata) balance and ageing.",
            (
                Column("customer_name", TEXT, "Customer name"),
                Column("phone", TEXT, "Customer phone number"),
                Column("balance_due", NUMBER, "Total amount the customer owes in PKR", PKR),
                Column("credit_limit", NUMBER, "Credit limit in PKR (0 = none)", PKR),
                Column("due_0_30", NUMBER, "Amount owed on sales 0-30 days old", PKR),
                Column("due_31_60", NUMBER, "Amount owed on sales 31-60 days old", PKR),
                Column("due_over_60", NUMBER, "Amount owed on sales more than 60 days old", PKR),
                Column("last_sale_date", DATE, "Date of the customer's most recent sale"),
                Column("over_credit_limit", BOOL, "True when balance exceeds a non-zero credit limit"),
            ),
        ),
        Dataset(
            "stock",
            "Current stock on hand per product and unit.",
            (
                Column("product_name", TEXT, "Product name"),
                Column("sku", TEXT, "Product SKU"),
                Column("category_name", TEXT, "Product category"),
                Column("unit_name", TEXT, "Unit"),
                Column("quantity", NUMBER, "Quantity on hand", COUNT),
                Column("low_stock_level", NUMBER, "Alert threshold", COUNT),
                Column("is_low_stock", BOOL, "True when stock alert is on and quantity is at or below the threshold"),
                Column("sale_price", NUMBER, "Sale price per unit in PKR", PKR),
            ),
        ),
        Dataset(
            "expiring_stock",
            "Purchased stock lots that carry an expiry date and still have quantity left.",
            (
                Column("product_name", TEXT, "Product name"),
                Column("unit_name", TEXT, "Unit"),
                Column("purchase_reference", TEXT, "Purchase (procurement) the lot came from"),
                Column("expiry_date", DATE, "Expiry date"),
                Column("days_to_expiry", NUMBER, "Days until expiry (negative = already expired)", DAYS),
                Column("quantity_left", NUMBER, "Quantity remaining from this lot", COUNT),
            ),
        ),
        Dataset(
            "purchases",
            "One row per purchase (procurement) from a supplier.",
            (
                Column("purchase_date", DATE, "Date of the purchase"),
                Column("supplier_name", TEXT, "Supplier"),
                Column("invoice_reference", TEXT, "Supplier invoice reference"),
                Column("value", NUMBER, "Purchase value in PKR", PKR),
                Column("payment_status", TEXT, "paid or unpaid"),
            ),
        ),
        Dataset(
            "supplier_balances",
            "One row per supplier with amounts due and paid.",
            (
                Column("supplier_name", TEXT, "Supplier"),
                Column("amount_due", NUMBER, "Amount the shop owes the supplier in PKR", PKR),
                Column("amount_paid", NUMBER, "Amount paid to the supplier in PKR", PKR),
            ),
        ),
        Dataset(
            "expenses",
            "One row per expense the shop recorded (rent, electricity, wages ...).",
            (
                Column("expense_date", DATE, "Date of the expense"),
                Column("category", TEXT, "What it was for"),
                Column("note", TEXT, "Note"),
                Column("amount", NUMBER, "Amount in PKR", PKR),
            ),
        ),
        Dataset(
            "daybook_entries",
            "One row per cash-book entry, when the shop's system keeps a cash book.",
            (
                Column("entry_date", DATE, "Date of the entry"),
                Column("direction", TEXT, "Kind of entry: money in or out, or the system's own type"),
                Column("description", TEXT, "What it was"),
                Column("amount", NUMBER, "Amount in PKR", PKR),
            ),
        ),
    )
}

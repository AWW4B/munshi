"""From a confirmed mapping to the read-only SQL behind every catalog dataset -- the same way for every POS.

This replaces SQL written by hand against one POS's tables. Each catalog dataset (sales, sale_items,
customer_balances, stock, expiring_stock, purchases, supplier_balances, expenses, daybook_entries) is assembled from
the concepts the mapping links to the shop's tables. A dataset whose concepts are not ready is not built at all, and
says why, so the screen that needs it shows a message instead of a wrong number.

Two promises hold for every statement built here:
  * Every identifier came out of the mapping, was checked against the schema profile, and is quoted here. No text
    from the network or from the owner is ever placed into SQL; filter values are short literals checked in
    mapping.py, and the date is a date object rendered by Python.
  * Every (table, column) a statement reads is recorded in `reads`. The executor gives SQLite exactly that list as
    its authorizer, so even a bug here cannot read a column the mapping does not name.

`today` is passed in rather than read from the clock inside SQL, so a number is the same whether it is computed at
23:59 or 00:01, and tests are deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import mapping as M
from .concepts import CONCEPTS
from .profile import quote

DATASETS = ("sales", "sale_items", "customer_balances", "stock", "expiring_stock", "purchases", "supplier_balances",
            "expenses", "daybook_entries")


@dataclass
class Derived:
    sql: dict[str, str] = field(default_factory=dict)
    reads: set[tuple[str, str]] = field(default_factory=set)
    unavailable: dict[str, str] = field(default_factory=dict)

    @property
    def tables(self) -> set[str]:
        return {t for t, _ in self.reads}


class _Block:
    """One FROM clause being assembled: its alias counter, its extra joins, and the reads it makes."""

    def __init__(self, derived: Derived, mapping: dict, prefix: str):
        self.derived, self.mapping, self.prefix = derived, mapping, prefix
        self.joins: list[str] = []
        self._n = 0

    def alias(self) -> str:
        self._n += 1
        return f"{self.prefix}{self._n}"

    def col(self, alias: str, table: str, column: str) -> str:
        self.derived.reads.add((table, column))
        return f"{alias}.{quote(column)}"

    def table(self, name: str) -> str:
        self.derived.reads.add((name, ""))
        return quote(name)


def _lit(value) -> str:
    """A filter value as a literal. Strings were limited to plain characters in mapping.py; quotes are doubled anyway."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def _today(today: date) -> str:
    return f"'{today.isoformat()}'"


class Builder:
    def __init__(self, mapping: dict, today: date):
        self.mapping, self.today = mapping, today
        self.derived = Derived()

    # ---------------------------------------------------------------- concepts
    def ready(self, name: str) -> bool:
        return M.ready(self.mapping, name)

    def entry(self, name: str) -> dict:
        return self.mapping["concepts"][name]

    def fields(self, name: str) -> dict:
        return M.usable_fields(self.mapping, name)

    def has(self, concept: str, field_name: str) -> bool:
        return field_name in self.fields(concept)

    # ---------------------------------------------------------------- expressions
    def expr(self, block: _Block, concept: str, field_name: str, alias: str, product_alias: str | None = None) -> str | None:
        """The SQL for one mapped field on a row aliased `alias`. None when the field is not usable."""
        spec = self.fields(concept).get(field_name)
        if spec is None:
            return None
        source = spec["source"]
        table = self.entry(concept)["table"]
        if source.get("concept") == "product":
            if product_alias is None:
                return None
            alias, table = product_alias, self.entry("product")["table"]
        if "concat" in source:
            parts = " || ' ' || ".join(f"COALESCE({block.col(alias, table, c)}, '')" for c in source["concat"])
            fallback = block.col(alias, table, source["fallback"]) if source.get("fallback") else "NULL"
            return f"COALESCE(NULLIF(TRIM({parts}), ''), {fallback})"
        value = block.col(alias, table, source["column"])
        if "lookup" in source:
            lookup = source["lookup"]
            la = block.alias()
            block.joins.append(f"LEFT JOIN {block.table(lookup['table'])} {la} "
                               f"ON {block.col(la, lookup['table'], lookup['key'])} = {value}")
            value = block.col(la, lookup["table"], lookup["value"])
        fmt = source.get("date_format")
        if fmt == "epoch":
            return f"date({value}, 'unixepoch', 'localtime')"
        if fmt == "epoch_ms":
            return f"date({value} / 1000, 'unixepoch', 'localtime')"
        if fmt == "iso":
            return f"date({value})"
        return value

    def where(self, block: _Block, concept: str, alias: str) -> list[str]:
        """The concept's row filters and link, as conditions on `alias`."""
        entry, table, out = self.entry(concept), self.entry(concept)["table"], []
        for f in entry.get("filters") or []:
            col = block.col(alias, table, f["column"])
            op, values = f["op"], f["values"]
            if op == "eq":
                out.append(f"{col} = {_lit(values[0])}")
            elif op == "ne":
                out.append(f"{col} != {_lit(values[0])}")
            elif op in ("in", "not_in"):
                listed = ", ".join(_lit(v) for v in values) or "NULL"
                out.append(f"{col} {'IN' if op == 'in' else 'NOT IN'} ({listed})")
            elif op == "not_null":
                out.append(f"{col} IS NOT NULL")
            elif op == "is_null":
                out.append(f"{col} IS NULL")
        link = entry.get("exists")
        if link:
            previous_alias, previous_table, joins = alias, table, []
            first_alias = None
            for hop in link["via"]:
                ha = block.alias()
                condition = f"{block.col(ha, hop['table'], hop['on'][1])} = {block.col(previous_alias, previous_table, hop['on'][0])}"
                if first_alias is None:
                    first_alias, first_table, first_condition = ha, hop["table"], condition
                else:
                    joins.append(f"JOIN {block.table(hop['table'])} {ha} ON {condition}")
                previous_alias, previous_table = ha, hop["table"]
            (column, value), = link["where"].items()
            tail = f"{block.col(previous_alias, previous_table, column)} = {_lit(value)}"
            out.append(f"EXISTS (SELECT 1 FROM {block.table(first_table)} {first_alias} {' '.join(joins)} "
                       f"WHERE {first_condition} AND {tail})")
        return out

    def missing(self, dataset: str, *concepts: str) -> bool:
        """True (and the reason recorded) when a dataset cannot be built because a concept is not ready."""
        for name in concepts:
            if not self.ready(name):
                status = M.concept_status(self.mapping, name)
                label = CONCEPTS[name].label.lower()
                reason = (f"{CONCEPTS[name].label} are not linked to a table yet." if status["status"] == "unmapped"
                          else f"The {label} mapping needs review (" + ", ".join(status["missing"] + status["unsure"]) + ").")
                self.derived.unavailable[dataset] = reason
                return True
        return False

    # ---------------------------------------------------------------- the shared sales base
    def sales_base(self, prefix: str) -> str | None:
        """One row per completed sale with what was paid and what is due. Used by sales and customer_balances."""
        if not self.ready("sale"):
            return None
        b = _Block(self.derived, self.mapping, prefix)
        s = b.alias()
        sale_table = self.entry("sale")["table"]
        sale_id = self.expr(b, "sale", "id", s)
        total = f"COALESCE({self.expr(b, 'sale', 'total', s)}, 0)"
        sale_date = self.expr(b, "sale", "date", s)
        customer_ref = self.expr(b, "sale", "customer_ref", s) or "NULL"
        name_parts = []
        if self.ready("customer") and self.has("sale", "customer_ref"):
            c = b.alias()
            b.joins.append(f"LEFT JOIN {b.table(self.entry('customer')['table'])} {c} "
                           f"ON {self.expr(b, 'customer', 'id', c)} = {customer_ref}")
            name_parts.append(self.expr(b, "customer", "name", c))
        if self.has("sale", "customer_name"):
            name_parts.append(self.expr(b, "sale", "customer_name", s))
        empty_text = "''"
        customer_name = "COALESCE(" + ", ".join(name_parts + [empty_text]) + ")"
        if self.ready("payment"):
            pay, pa = b.alias(), b.alias()
            pay_table = self.entry("payment")["table"]
            conditions = self.where(b, "payment", pa)
            b.joins.append(
                f"LEFT JOIN (SELECT {self.expr(b, 'payment', 'sale_ref', pa)} AS ref, "
                f"SUM(COALESCE({self.expr(b, 'payment', 'amount', pa)}, 0)) AS paid "
                f"FROM {b.table(pay_table)} {pa}" + (f" WHERE {' AND '.join(conditions)}" if conditions else "")
                + f" GROUP BY {self.expr(b, 'payment', 'sale_ref', pa)}) {pay} ON {pay}.ref = {sale_id}")
            paid = f"COALESCE({pay}.paid, 0)"
        elif self.has("sale", "paid"):
            paid = f"COALESCE({self.expr(b, 'sale', 'paid', s)}, 0)"
        else:
            paid = "0"
        code = self.expr(b, "sale", "code", s)
        order_code = f"COALESCE({code}, CAST({sale_id} AS TEXT))" if code else f"CAST({sale_id} AS TEXT)"
        conditions = self.where(b, "sale", s)
        return (f"SELECT {sale_id} AS sale_id, {customer_ref} AS customer_ref, {order_code} AS order_code, "
                f"{sale_date} AS sale_date, {customer_name} AS customer_name, ROUND({total}, 2) AS total, "
                f"ROUND({paid}, 2) AS paid, ROUND(MAX({total} - {paid}, 0), 2) AS due, "
                f"CAST(julianday({_today(self.today)}) - julianday({sale_date}) AS INTEGER) AS days_outstanding "
                f"FROM {b.table(sale_table)} {s} {' '.join(b.joins)}"
                + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))

    # ---------------------------------------------------------------- datasets
    def sales(self) -> None:
        if self.missing("sales", "sale"):
            return
        base = self.sales_base("sb")
        self.derived.sql["sales"] = (
            "SELECT order_code, sale_date, customer_name, "
            "CASE WHEN due <= 0 THEN 'paid' WHEN paid > 0 THEN 'partially_paid' ELSE 'unpaid' END AS payment_status, "
            f"total, paid, due, days_outstanding FROM ({base})")

    def sale_items(self) -> None:
        if self.missing("sale_items", "sale_line", "sale"):
            return
        if not (self.has("sale_line", "line_total") or self.has("sale_line", "unit_price")):
            self.derived.unavailable["sale_items"] = "Sale lines need a line total or a unit price."
            return
        b = _Block(self.derived, self.mapping, "si")
        line, s = b.alias(), b.alias()
        sale_id = self.expr(b, "sale", "id", s)
        b.joins.append(f"JOIN {b.table(self.entry('sale')['table'])} {s} ON {sale_id} = {self.expr(b, 'sale_line', 'sale_ref', line)}")
        names = [self.expr(b, "sale_line", "product_name", line)]
        categories = [self.expr(b, "sale_line", "category", line)]
        units = [self.expr(b, "sale_line", "unit", line)]
        if self.ready("product") and self.has("sale_line", "product_ref"):
            p = b.alias()
            b.joins.append(f"LEFT JOIN {b.table(self.entry('product')['table'])} {p} "
                           f"ON {self.expr(b, 'product', 'id', p)} = {self.expr(b, 'sale_line', 'product_ref', line)}")
            names.append(self.expr(b, "product", "name", p))
            categories.append(self.expr(b, "product", "category", p))
            units.append(self.expr(b, "product", "unit", p))
        customer = []
        if self.ready("customer") and self.has("sale", "customer_ref"):
            c = b.alias()
            b.joins.append(f"LEFT JOIN {b.table(self.entry('customer')['table'])} {c} "
                           f"ON {self.expr(b, 'customer', 'id', c)} = {self.expr(b, 'sale', 'customer_ref', s)}")
            customer.append(self.expr(b, "customer", "name", c))
        if self.has("sale", "customer_name"):
            customer.append(self.expr(b, "sale", "customer_name", s))
        quantity = f"COALESCE({self.expr(b, 'sale_line', 'quantity', line)}, 0)"
        unit_price = self.expr(b, "sale_line", "unit_price", line)
        line_total = self.expr(b, "sale_line", "line_total", line)
        price_sql = unit_price or f"{line_total} / NULLIF({quantity}, 0)"
        total_sql = line_total or f"{quantity} * {unit_price}"
        code = self.expr(b, "sale", "code", s)
        conditions = self.where(b, "sale", s) + self.where(b, "sale_line", line)
        coalesce = lambda parts, empty="NULL": f"COALESCE({', '.join([p for p in parts if p] + [empty])})"  # noqa: E731
        self.derived.sql["sale_items"] = (
            f"SELECT {self.expr(b, 'sale', 'date', s)} AS sale_date, "
            f"{f'COALESCE({code}, CAST({sale_id} AS TEXT))' if code else f'CAST({sale_id} AS TEXT)'} AS order_code, "
            f"{coalesce(customer, chr(39) * 2)} AS customer_name, {coalesce(names, chr(39) * 2)} AS product_name, "
            f"{coalesce(categories)} AS category_name, {coalesce(units)} AS unit_name, {quantity} AS quantity, "
            f"ROUND({price_sql}, 2) AS unit_price, ROUND({total_sql}, 2) AS line_total "
            f"FROM {b.table(self.entry('sale_line')['table'])} {line} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))

    def customer_balances(self) -> None:
        if self.missing("customer_balances", "customer", "sale"):
            return
        if not self.has("sale", "customer_ref"):
            self.derived.unavailable["customer_balances"] = "Sales are not linked to customers in the mapping."
            return
        base = self.sales_base("cb")
        b = _Block(self.derived, self.mapping, "cc")
        c = b.alias()
        limit = self.expr(b, "customer", "credit_limit", c) or "0"
        phone = self.expr(b, "customer", "phone", c) or "NULL"
        name = self.expr(b, "customer", "name", c)
        cid = self.expr(b, "customer", "id", c)
        conditions = self.where(b, "customer", c)
        bucket = lambda cond: f"ROUND(COALESCE(SUM(CASE WHEN {cond} THEN bal.due END), 0), 2)"  # noqa: E731
        self.derived.sql["customer_balances"] = (
            f"SELECT {name} AS customer_name, {phone} AS phone, ROUND(COALESCE(SUM(bal.due), 0), 2) AS balance_due, "
            f"ROUND(COALESCE({limit}, 0), 2) AS credit_limit, {bucket('bal.days_outstanding <= 30')} AS due_0_30, "
            f"{bucket('bal.days_outstanding BETWEEN 31 AND 60')} AS due_31_60, {bucket('bal.days_outstanding > 60')} AS due_over_60, "
            f"MAX(bal.sale_date) AS last_sale_date, "
            f"(COALESCE({limit}, 0) > 0 AND COALESCE(SUM(bal.due), 0) > COALESCE({limit}, 0)) AS over_credit_limit "
            f"FROM {b.table(self.entry('customer')['table'])} {c} {' '.join(b.joins)} "
            f"LEFT JOIN ({base}) bal ON bal.customer_ref = {cid}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else "")
            + f" GROUP BY {cid}")

    def stock(self) -> None:
        if self.missing("stock", "stock_level", "product"):
            return
        b = _Block(self.derived, self.mapping, "st")
        stock_table, product_table = self.entry("stock_level")["table"], self.entry("product")["table"]
        p = b.alias()
        pid = self.expr(b, "product", "id", p)
        if stock_table == product_table:
            # Stock kept on the product row itself.
            q, source = p, f"{b.table(product_table)} {p}"
            quantity = f"COALESCE({self.expr(b, 'stock_level', 'quantity', q, p)}, 0)"
        elif self.entry("stock_level").get("aggregate"):
            # A ledger of movements: on-hand is their sum per product. Products with no movements have none.
            q, agg = b.alias(), b.alias()
            ref = self.expr(b, "stock_level", "product_ref", q)
            b.joins.append(f"LEFT JOIN (SELECT {ref} AS ref, SUM(COALESCE({self.expr(b, 'stock_level', 'quantity', q)}, 0)) AS qty "
                           f"FROM {b.table(stock_table)} {q} GROUP BY {ref}) {agg} ON {agg}.ref = {pid}")
            source, quantity = f"{b.table(product_table)} {p}", f"COALESCE({agg}.qty, 0)"
        else:
            q = b.alias()
            source = f"{b.table(stock_table)} {q} JOIN {b.table(product_table)} {p} ON {pid} = {self.expr(b, 'stock_level', 'product_ref', q)}"
            quantity = f"COALESCE({self.expr(b, 'stock_level', 'quantity', q)}, 0)"
        on_stock = lambda f: self.expr(b, "stock_level", f, q, p)  # noqa: E731
        unit = on_stock("unit") or self.expr(b, "product", "unit", p) or "NULL"
        low = on_stock("low_level") or self.expr(b, "product", "low_level", p) or "0"
        alert = on_stock("alert_enabled") or self.expr(b, "product", "alert_enabled", p) or "1"
        price = on_stock("sale_price") or self.expr(b, "product", "sale_price", p)
        conditions = self.where(b, "product", p)
        if stock_table != product_table and not self.entry("stock_level").get("aggregate"):
            conditions += self.where(b, "stock_level", q)
        self.derived.sql["stock"] = (
            f"SELECT {self.expr(b, 'product', 'name', p)} AS product_name, {self.expr(b, 'product', 'sku', p) or 'NULL'} AS sku, "
            f"{self.expr(b, 'product', 'category', p) or 'NULL'} AS category_name, {unit} AS unit_name, {quantity} AS quantity, "
            f"COALESCE({low}, 0) AS low_stock_level, "
            f"(COALESCE({alert}, 1) = 1 AND {quantity} <= COALESCE({low}, 0)) AS is_low_stock, "
            f"ROUND({price or 'NULL'}, 2) AS sale_price FROM {source} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))

    def expiring_stock(self) -> None:
        if self.missing("expiring_stock", "stock_lot"):
            return
        b = _Block(self.derived, self.mapping, "ex")
        lot = b.alias()
        expiry = self.expr(b, "stock_lot", "expiry_date", lot)
        left = f"COALESCE({self.expr(b, 'stock_lot', 'quantity_left', lot)}, 0)"
        conditions = self.where(b, "stock_lot", lot) + [f"{expiry} IS NOT NULL", f"{left} > 0"]
        self.derived.sql["expiring_stock"] = (
            f"SELECT {self.expr(b, 'stock_lot', 'product_name', lot)} AS product_name, "
            f"{self.expr(b, 'stock_lot', 'unit', lot) or 'NULL'} AS unit_name, "
            f"{self.expr(b, 'stock_lot', 'reference', lot) or 'NULL'} AS purchase_reference, {expiry} AS expiry_date, "
            f"CAST(julianday({expiry}) - julianday({_today(self.today)}) AS INTEGER) AS days_to_expiry, {left} AS quantity_left "
            f"FROM {b.table(self.entry('stock_lot')['table'])} {lot} {' '.join(b.joins)} WHERE {' AND '.join(conditions)}")

    def purchases(self) -> None:
        if self.missing("purchases", "purchase"):
            return
        b = _Block(self.derived, self.mapping, "pu")
        pr = b.alias()
        value = f"COALESCE({self.expr(b, 'purchase', 'value', pr)}, 0)"
        status = self.expr(b, "purchase", "payment_status", pr)
        paid = self.expr(b, "purchase", "paid", pr)
        if status is None and paid is not None:
            status = f"CASE WHEN COALESCE({paid}, 0) >= {value} THEN 'paid' ELSE 'unpaid' END"
        conditions = self.where(b, "purchase", pr)
        self.derived.sql["purchases"] = (
            f"SELECT {self.expr(b, 'purchase', 'date', pr)} AS purchase_date, "
            f"{self.expr(b, 'purchase', 'supplier_name', pr) or 'NULL'} AS supplier_name, "
            f"{self.expr(b, 'purchase', 'reference', pr) or 'NULL'} AS invoice_reference, ROUND({value}, 2) AS value, "
            f"{status or 'NULL'} AS payment_status FROM {b.table(self.entry('purchase')['table'])} {pr} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))

    def supplier_balances(self) -> None:
        b = _Block(self.derived, self.mapping, "sp")
        if self.ready("supplier") and self.has("supplier", "amount_due"):
            sp = b.alias()
            conditions = self.where(b, "supplier", sp)
            self.derived.sql["supplier_balances"] = (
                f"SELECT {self.expr(b, 'supplier', 'name', sp)} AS supplier_name, "
                f"ROUND(COALESCE({self.expr(b, 'supplier', 'amount_due', sp)}, 0), 2) AS amount_due, "
                f"ROUND(COALESCE({self.expr(b, 'supplier', 'amount_paid', sp) or '0'}, 0), 2) AS amount_paid "
                f"FROM {b.table(self.entry('supplier')['table'])} {sp} {' '.join(b.joins)}"
                + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))
            return
        # No running balance on the supplier: work it out from the purchases themselves.
        if self.missing("supplier_balances", "purchase"):
            return
        if not self.has("purchase", "supplier_name"):
            self.derived.unavailable["supplier_balances"] = "Purchases are not linked to suppliers in the mapping."
            return
        pr = b.alias()
        value = f"COALESCE({self.expr(b, 'purchase', 'value', pr)}, 0)"
        paid = f"COALESCE({self.expr(b, 'purchase', 'paid', pr) or '0'}, 0)"
        supplier = self.expr(b, "purchase", "supplier_name", pr)
        conditions = self.where(b, "purchase", pr)
        self.derived.sql["supplier_balances"] = (
            f"SELECT {supplier} AS supplier_name, ROUND(SUM(MAX({value} - {paid}, 0)), 2) AS amount_due, "
            f"ROUND(SUM({paid}), 2) AS amount_paid FROM {b.table(self.entry('purchase')['table'])} {pr} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else "") + f" GROUP BY {supplier}")

    def expenses(self) -> None:
        if self.missing("expenses", "expense"):
            return
        b = _Block(self.derived, self.mapping, "xp")
        e = b.alias()
        conditions = self.where(b, "expense", e)
        self.derived.sql["expenses"] = (
            f"SELECT {self.expr(b, 'expense', 'date', e)} AS expense_date, {self.expr(b, 'expense', 'category', e) or 'NULL'} AS category, "
            f"{self.expr(b, 'expense', 'note', e) or 'NULL'} AS note, ROUND(COALESCE({self.expr(b, 'expense', 'amount', e)}, 0), 2) AS amount "
            f"FROM {b.table(self.entry('expense')['table'])} {e} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))

    def daybook_entries(self) -> None:
        if self.missing("daybook_entries", "daybook_entry"):
            return
        b = _Block(self.derived, self.mapping, "db")
        d = b.alias()
        conditions = self.where(b, "daybook_entry", d)
        self.derived.sql["daybook_entries"] = (
            f"SELECT {self.expr(b, 'daybook_entry', 'date', d)} AS entry_date, "
            f"{self.expr(b, 'daybook_entry', 'direction', d) or 'NULL'} AS direction, "
            f"{self.expr(b, 'daybook_entry', 'description', d) or 'NULL'} AS description, "
            f"ROUND(COALESCE({self.expr(b, 'daybook_entry', 'amount', d)}, 0), 2) AS amount "
            f"FROM {b.table(self.entry('daybook_entry')['table'])} {d} {' '.join(b.joins)}"
            + (f" WHERE {' AND '.join(conditions)}" if conditions else ""))


def build(mapping: dict, today: date) -> Derived:
    """Every dataset that can be built from this mapping, the reads it needs, and why the rest cannot."""
    builder = Builder(mapping, today)
    for name in DATASETS:
        getattr(builder, name)()
    return builder.derived


def available(mapping: dict, today: date | None = None) -> dict[str, list[str]]:
    """Datasets this mapping can answer, with their columns -- the shape protocol.available_spec expects."""
    from munshi_protocol import DATASETS as CATALOG

    built = build(mapping, today or date.today())
    return {name: [c.name for c in CATALOG[name].columns] for name in built.sql if name in CATALOG}

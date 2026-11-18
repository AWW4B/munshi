"""Three shop databases with three different schemas, holding the same shop's data.

They exist so the generic POS layer can be tested the way it will be used: on a schema it has never seen. The same
logical shop -- three customers, four products, five sales with their lines, payments against them, two expenses --
is written into:

  default   Munshi's own shop database (agent/munshi_agent/localdb/schema.py), exactly as first run creates it
  custom    an invented POS with its own names: tbl_invoice, tbl_client, tbl_item, tbl_receipt ...
  nexopos   a NexoPOS-shaped database (nexopos_orders, nexopos_orders_products, nexopos_users ...)

Every fixed screen should report identical numbers from all three. If one disagrees, a mapping or the compiler is
wrong -- that is the test.

Dates are fixed, and relative to TODAY, so ageing and "this month" are deterministic.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

TODAY = date(2026, 11, 18)


def _day(n: int) -> str:
    return (TODAY - timedelta(days=n)).isoformat()


def _epoch(n: int) -> float:
    from datetime import datetime, timezone

    d = TODAY - timedelta(days=n)
    return datetime(d.year, d.month, d.day, 10, 0, tzinfo=timezone.utc).timestamp()


# ---------------------------------------------------------------------------- the one shop, logically
CUSTOMERS = [
    # id, name, phone, credit_limit
    ("c1", "Al-Shifa Pharmacy", "+92 321 0000001", 150000),
    ("c2", "Rehman Medicos", "+92 333 0000002", 0),
    ("c3", "Madina Clinic", "+92 300 0000003", 50000),
]
PRODUCTS = [
    # id, name, sku, category, unit, sale_price, reorder_level, stock_on_hand
    ("p1", "Panadol 500mg", "PAN-500", "Tablets", "box", 120.0, 10, 40),
    ("p2", "Brufen 400mg", "BRU-400", "Tablets", "box", 95.0, 10, 6),
    ("p3", "Cough Syrup", "COF-120", "Syrups", "bottle", 180.0, 5, 12),
    ("p4", "Bandage Roll", "BAN-001", "Dressings", "piece", 40.0, 20, 0),
]
SALES = [
    # id, code, days_ago, customer_id, lines[(product_id, qty, unit_price)]
    ("s1", "INV-001", 2, "c1", [("p1", 10, 120.0), ("p3", 2, 180.0)]),
    ("s2", "INV-002", 5, "c2", [("p2", 4, 95.0)]),
    ("s3", "INV-003", 40, "c1", [("p1", 5, 120.0), ("p4", 10, 40.0)]),
    ("s4", "INV-004", 75, "c3", [("p3", 3, 180.0)]),
    ("s5", "INV-005", 0, "c2", [("p1", 1, 120.0), ("p2", 1, 95.0)]),
]
PAYMENTS = [
    # sale_id, amount, days_ago
    ("s1", 1560.0, 2),          # paid in full
    ("s2", 200.0, 5),           # part paid: 180 due
    ("s3", 0.0, 40),            # nothing paid: 1000 due
    ("s5", 215.0, 0),           # paid in full
]                               # s4: no payment row at all: 540 due
EXPENSES = [
    # days_ago, category, amount, note
    (1, "Rent", 25000.0, "November rent"),
    (3, "Electricity", 4200.0, "Bill"),
]


def line_total(qty, price):
    return round(qty * price, 2)


def sale_total(lines):
    return round(sum(line_total(q, p) for _, q, p in lines), 2)


def paid_for(sale_id):
    return round(sum(a for s, a, _ in PAYMENTS if s == sale_id), 2)


# ---------------------------------------------------------------------------- default: Munshi's own database
def default_db(path: Path) -> Path:
    from munshi_agent.localdb import schema

    conn = sqlite3.connect(path)
    for _, script in schema.MIGRATIONS:
        conn.executescript(script)
    now = _epoch(0)
    conn.executemany("INSERT INTO customers (id, name, phone, credit_limit, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                     [(i, n, ph, lim, now, now) for i, n, ph, lim in CUSTOMERS])
    conn.executemany("INSERT INTO products (id, name, sku, category, unit, sale_price, reorder_level, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?)",
                     [(i, n, sku, cat, unit, price, reorder, now, now) for i, n, sku, cat, unit, price, reorder, _ in PRODUCTS])
    names = {i: n for i, n, *_ in PRODUCTS}
    customers = {i: n for i, n, *_ in CUSTOMERS}
    for sid, code, ago, cust, lines in SALES:
        total = sale_total(lines)
        conn.execute("INSERT INTO entries (id, kind, party_id, party_name, amount, paid, note, status, created_at, confirmed_at) "
                     "VALUES (?, 'sale', ?, ?, ?, ?, ?, 'confirmed', ?, ?)",
                     (sid, cust, customers[cust], total, paid_for(sid), code, _epoch(ago), _epoch(ago)))
        for pid, qty, price in lines:
            conn.execute("INSERT INTO entry_items (entry_id, product_id, product_name, quantity, unit_price, line_total) "
                         "VALUES (?,?,?,?,?,?)", (sid, pid, names[pid], qty, price, line_total(qty, price)))
    for n, (sid, amount, ago) in enumerate(PAYMENTS):
        if amount:
            sale = next(s for s in SALES if s[0] == sid)
            conn.execute("INSERT INTO entries (id, kind, party_id, party_name, amount, note, status, created_at, confirmed_at) "
                         "VALUES (?, 'payment_received', ?, ?, ?, ?, 'confirmed', ?, ?)",
                         (f"pay{n}", sale[3], customers[sale[3]], amount, f"for {sid}", _epoch(ago), _epoch(ago)))
    for n, (ago, category, amount, note) in enumerate(EXPENSES):
        conn.execute("INSERT INTO entries (id, kind, party_name, amount, note, status, created_at, confirmed_at) "
                     "VALUES (?, 'expense', ?, ?, ?, 'confirmed', ?, ?)", (f"exp{n}", category, amount, note, _epoch(ago), _epoch(ago)))
    for pid, *_, on_hand in PRODUCTS:
        conn.execute("INSERT INTO stock_moves (product_id, quantity, kind, at) VALUES (?, ?, 'adjustment', ?)", (pid, on_hand, now))
    conn.commit()
    conn.close()
    return path


# ---------------------------------------------------------------------------- custom: a POS nobody has seen
CUSTOM_DDL = """
CREATE TABLE tbl_client (client_no INTEGER PRIMARY KEY, client_title TEXT NOT NULL, mobile_no TEXT, max_credit NUMERIC DEFAULT 0);
CREATE TABLE tbl_item (item_code TEXT PRIMARY KEY, item_desc TEXT NOT NULL, barcode TEXT, item_group TEXT, uom TEXT,
                       rate NUMERIC, min_qty NUMERIC, qty_in_hand NUMERIC);
CREATE TABLE tbl_invoice (inv_no TEXT PRIMARY KEY, inv_dt TEXT NOT NULL, client_no INTEGER REFERENCES tbl_client(client_no),
                          grand_total NUMERIC NOT NULL, state TEXT NOT NULL);
CREATE TABLE tbl_invoice_line (line_id INTEGER PRIMARY KEY, inv_no TEXT NOT NULL REFERENCES tbl_invoice(inv_no),
                               item_code TEXT REFERENCES tbl_item(item_code), qty NUMERIC, rate NUMERIC, amount NUMERIC);
CREATE TABLE tbl_receipt (receipt_id INTEGER PRIMARY KEY, inv_no TEXT REFERENCES tbl_invoice(inv_no), received NUMERIC, received_dt TEXT);
CREATE TABLE tbl_expense (exp_id INTEGER PRIMARY KEY, exp_dt TEXT, head TEXT, amt NUMERIC, remarks TEXT);
CREATE INDEX idx_invoice_dt ON tbl_invoice(inv_dt);
"""


def custom_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(CUSTOM_DDL)
    client_no = {cid: n + 1 for n, (cid, *_) in enumerate(CUSTOMERS)}
    conn.executemany("INSERT INTO tbl_client VALUES (?,?,?,?)",
                     [(client_no[i], n, ph, lim) for i, n, ph, lim in CUSTOMERS])
    conn.executemany("INSERT INTO tbl_item VALUES (?,?,?,?,?,?,?,?)",
                     [(i, n, sku, cat, unit, price, reorder, on_hand) for i, n, sku, cat, unit, price, reorder, on_hand in PRODUCTS])
    for sid, code, ago, cust, lines in SALES:
        conn.execute("INSERT INTO tbl_invoice VALUES (?,?,?,?, 'posted')", (code, _day(ago), client_no[cust], sale_total(lines)))
        for pid, qty, price in lines:
            conn.execute("INSERT INTO tbl_invoice_line (inv_no, item_code, qty, rate, amount) VALUES (?,?,?,?,?)",
                         (code, pid, qty, price, line_total(qty, price)))
    codes = {sid: code for sid, code, *_ in SALES}
    for sid, amount, ago in PAYMENTS:
        if amount:
            conn.execute("INSERT INTO tbl_receipt (inv_no, received, received_dt) VALUES (?,?,?)", (codes[sid], amount, _day(ago)))
    for ago, category, amount, note in EXPENSES:
        conn.execute("INSERT INTO tbl_expense (exp_dt, head, amt, remarks) VALUES (?,?,?,?)", (_day(ago), category, amount, note))
    # A draft invoice the POS never completed: it must not count anywhere.
    conn.execute("INSERT INTO tbl_invoice VALUES ('INV-DRAFT', ?, 1, 99999, 'draft')", (_day(1),))
    conn.commit()
    conn.close()
    return path


# ---------------------------------------------------------------------------- nexopos: the shape NexoPOS uses
NEXOPOS_DDL = """
CREATE TABLE nexopos_users (id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, last_name TEXT, phone TEXT,
                            credit_limit_amount NUMERIC DEFAULT 0);
CREATE TABLE nexopos_products_categories (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE nexopos_products (id INTEGER PRIMARY KEY, name TEXT, sku TEXT, category_id INTEGER REFERENCES nexopos_products_categories(id),
                               status TEXT);
CREATE TABLE nexopos_units (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE nexopos_products_unit_quantities (id INTEGER PRIMARY KEY, product_id INTEGER REFERENCES nexopos_products(id),
                               unit_id INTEGER REFERENCES nexopos_units(id), quantity NUMERIC, low_quantity NUMERIC,
                               stock_alert_enabled INTEGER, sale_price NUMERIC);
CREATE TABLE nexopos_orders (id INTEGER PRIMARY KEY, code TEXT, customer_id INTEGER REFERENCES nexopos_users(id),
                             payment_status TEXT, total NUMERIC, created_at TEXT);
CREATE TABLE nexopos_orders_products (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES nexopos_orders(id),
                             product_id INTEGER, product_category_id INTEGER, name TEXT, unit_name TEXT,
                             quantity NUMERIC, unit_price NUMERIC, total_price NUMERIC);
CREATE TABLE nexopos_orders_payments (id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES nexopos_orders(id), value NUMERIC,
                             created_at TEXT);
CREATE TABLE nexopos_expenses (id INTEGER PRIMARY KEY, name TEXT, value NUMERIC, created_at TEXT, description TEXT);
"""


def nexopos_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(NEXOPOS_DDL)
    user_id = {cid: n + 1 for n, (cid, *_) in enumerate(CUSTOMERS)}
    for cid, name, phone, limit in CUSTOMERS:
        first, _, last = name.partition(" ")
        conn.execute("INSERT INTO nexopos_users VALUES (?,?,?,?,?,?)", (user_id[cid], name.lower(), first, last, phone, limit))
    categories = sorted({p[3] for p in PRODUCTS})
    cat_id = {c: n + 1 for n, c in enumerate(categories)}
    for c, n in cat_id.items():
        conn.execute("INSERT INTO nexopos_products_categories VALUES (?, ?)", (n, c))
    units = sorted({p[4] for p in PRODUCTS})
    unit_id = {u: n + 1 for n, u in enumerate(units)}
    for u, n in unit_id.items():
        conn.execute("INSERT INTO nexopos_units VALUES (?, ?)", (n, u))
    prod_id = {p[0]: n + 1 for n, p in enumerate(PRODUCTS)}
    for pid, name, sku, cat, unit, price, reorder, on_hand in PRODUCTS:
        conn.execute("INSERT INTO nexopos_products VALUES (?,?,?,?, 'available')", (prod_id[pid], name, sku, cat_id[cat]))
        conn.execute("INSERT INTO nexopos_products_unit_quantities (product_id, unit_id, quantity, low_quantity, stock_alert_enabled, "
                     "sale_price) VALUES (?,?,?,?,1,?)", (prod_id[pid], unit_id[unit], on_hand, reorder, price))
    by_pid = {p[0]: p for p in PRODUCTS}
    for n, (sid, code, ago, cust, lines) in enumerate(SALES):
        total, paid = sale_total(lines), paid_for(sid)
        status = "paid" if paid >= total else ("partially_paid" if paid else "unpaid")
        conn.execute("INSERT INTO nexopos_orders VALUES (?,?,?,?,?,?)", (n + 1, code, user_id[cust], status, total, f"{_day(ago)} 10:00:00"))
        for pid, qty, price in lines:
            p = by_pid[pid]
            conn.execute("INSERT INTO nexopos_orders_products (order_id, product_id, product_category_id, name, unit_name, quantity, "
                         "unit_price, total_price) VALUES (?,?,?,?,?,?,?,?)",
                         (n + 1, prod_id[pid], cat_id[p[3]], p[1], p[4], qty, price, line_total(qty, price)))
    order_no = {sid: n + 1 for n, (sid, *_) in enumerate(SALES)}
    for sid, amount, ago in PAYMENTS:
        if amount:
            conn.execute("INSERT INTO nexopos_orders_payments (order_id, value, created_at) VALUES (?,?,?)",
                         (order_no[sid], amount, f"{_day(ago)} 11:00:00"))
    for ago, category, amount, note in EXPENSES:
        conn.execute("INSERT INTO nexopos_expenses (name, value, created_at, description) VALUES (?,?,?,?)",
                     (category, amount, f"{_day(ago)} 09:00:00", note))
    # An order NexoPOS holds but never completed: it must not count anywhere.
    conn.execute("INSERT INTO nexopos_orders VALUES (99, 'HOLD-1', 1, 'hold', 99999, ?)", (f"{_day(1)} 10:00:00",))
    conn.commit()
    conn.close()
    return path


BUILDERS = {"default": default_db, "custom": custom_db, "nexopos": nexopos_db}

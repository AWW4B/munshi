"""Tables of the shop's own database (product plan 04 section 3.2). Migrations are append-only: never edit one that has shipped."""

from __future__ import annotations

BASE = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT, credit_limit REAL NOT NULL DEFAULT 0, notes TEXT,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, deleted_at REAL);
CREATE INDEX IF NOT EXISTS customers_name ON customers(name);
CREATE TABLE IF NOT EXISTS suppliers (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, phone TEXT, notes TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL, deleted_at REAL);
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, sku TEXT, category TEXT, unit TEXT NOT NULL DEFAULT 'piece', sale_price REAL NOT NULL DEFAULT 0,
    cost_price REAL NOT NULL DEFAULT 0, reorder_level REAL NOT NULL DEFAULT 0, track_stock INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL, updated_at REAL NOT NULL, deleted_at REAL);
CREATE INDEX IF NOT EXISTS products_name ON products(name);
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('sale','purchase','payment_received','payment_made','expense')),
    party_id TEXT, party_name TEXT, amount REAL NOT NULL CHECK (amount >= 0), paid REAL NOT NULL DEFAULT 0, note TEXT,
    status TEXT NOT NULL CHECK (status IN ('draft','confirmed','cancelled','undone','awaiting_approval','rejected')),
    source TEXT NOT NULL DEFAULT 'app', created_by TEXT, created_on_device TEXT,
    created_at REAL NOT NULL, confirmed_at REAL, undone_at REAL);
CREATE INDEX IF NOT EXISTS entries_kind_time ON entries(kind, status, created_at);
CREATE INDEX IF NOT EXISTS entries_party ON entries(party_id, status);
CREATE TABLE IF NOT EXISTS entry_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT, entry_id TEXT NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
    product_id TEXT, product_name TEXT NOT NULL, quantity REAL NOT NULL, unit_price REAL NOT NULL, line_total REAL NOT NULL);
CREATE TABLE IF NOT EXISTS stock_moves (
    id INTEGER PRIMARY KEY AUTOINCREMENT, product_id TEXT NOT NULL REFERENCES products(id), quantity REAL NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('sale','purchase','adjustment','return')), reason TEXT, entry_id TEXT, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS stock_moves_product ON stock_moves(product_id);
CREATE TABLE IF NOT EXISTS local_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, actor TEXT, action TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS local_audit_no_update BEFORE UPDATE ON local_audit BEGIN SELECT RAISE(ABORT, 'local_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS local_audit_no_delete BEFORE DELETE ON local_audit BEGIN SELECT RAISE(ABORT, 'local_audit is append-only'); END;
"""

# User-defined tables. The registry maps the owner's names (any language, any spelling) to generated physical names, so nothing the
# owner types is ever used as an SQL identifier.
CUSTOM = """
CREATE TABLE IF NOT EXISTS custom_tables (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, physical TEXT NOT NULL UNIQUE, description TEXT, created_at REAL NOT NULL, archived_at REAL);
CREATE TABLE IF NOT EXISTS custom_columns (
    id TEXT PRIMARY KEY, table_id TEXT NOT NULL REFERENCES custom_tables(id), position INTEGER NOT NULL, label TEXT NOT NULL,
    physical TEXT NOT NULL, type TEXT NOT NULL CHECK (type IN ('text','integer','number','money','date','boolean','choice')),
    required INTEGER NOT NULL DEFAULT 0, choices TEXT, unit TEXT, created_at REAL NOT NULL, archived_at REAL,
    UNIQUE (table_id, physical));
CREATE INDEX IF NOT EXISTS custom_columns_table ON custom_columns(table_id, position);
"""

# (version, script). Version 1 is everything above.
MIGRATIONS = [(1, BASE + CUSTOM)]

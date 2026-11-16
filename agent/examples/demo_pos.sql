-- Entirely fictional records for exercising the discovery agent.
CREATE TABLE clients (
    id INTEGER PRIMARY KEY, full_name TEXT NOT NULL, mobile TEXT,
    balance REAL NOT NULL, credit_limit REAL NOT NULL, password TEXT
);
INSERT INTO clients VALUES
    (1, 'Demo Ayesha', '03000000001', 1250, 5000, 'dummy-not-a-real-password'),
    (2, 'Demo Bilal', '03000000002', 800, 3000, 'dummy-not-a-real-password'),
    (3, 'Demo Sana', '03000000003', 0, 2000, 'dummy-not-a-real-password');
CREATE TABLE inventory (
    id INTEGER PRIMARY KEY, sku TEXT, title TEXT,
    current_qty REAL, retail_price REAL, low_stock_level REAL
);
INSERT INTO inventory VALUES
    (1, 'R-01', 'Demo Rice 1kg', 12, 420, 5),
    (2, 'T-01', 'Demo Tea 250g', 3, 280, 5),
    (3, 'S-01', 'Demo Sugar 1kg', 20, 160, 5);
CREATE TABLE completed_sales (
    id INTEGER PRIMARY KEY, receipt_no TEXT, sale_date TEXT, customer_name TEXT,
    payment_status TEXT, total REAL, paid REAL, due REAL
);
INSERT INTO completed_sales VALUES
    (1, 'DEMO-001', '2026-11-16', 'Demo Ayesha', 'unpaid', 1250, 0, 1250),
    (2, 'DEMO-002', '2026-11-16', 'Demo Bilal', 'partially_paid', 1200, 400, 800),
    (3, 'DEMO-003', '2026-11-16', 'Demo Sana', 'paid', 840, 840, 0);

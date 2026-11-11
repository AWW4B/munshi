"""Physical SQL for each catalog dataset, written against the NexoPOS 6.x SQLite schema.

Each entry is a fixed, reviewed SELECT. The compiler only ever wraps these as a
subquery; nothing from the network is spliced into them. READ_TABLES lists every
table these queries touch and is enforced by the SQLite authorizer at run time.
"""

from __future__ import annotations

_COMPLETED = "('paid', 'partially_paid', 'unpaid', 'refunded', 'partially_refunded')"
def _person(t: str, fallback: str) -> str:
    """Display name from first/last name, falling back to another column (or '') when both are empty."""
    return f"COALESCE(NULLIF(TRIM(COALESCE({t}.first_name, '') || ' ' || COALESCE({t}.last_name, '')), ''), {fallback})"


_CUSTOMER_NAME = _person("u", "u.username")
_SUPPLIER_NAME = _person("s", "''")

_SALES_BASE = f"""
SELECT o.id AS order_id,
       o.customer_id AS customer_id,
       o.code AS order_code,
       date(o.created_at) AS sale_date,
       {_CUSTOMER_NAME} AS customer_name,
       o.payment_status AS payment_status,
       ROUND(o.total, 2) AS total,
       ROUND(COALESCE(p.paid, 0), 2) AS paid,
       ROUND(MAX(o.total - COALESCE(p.paid, 0), 0), 2) AS due,
       CAST(julianday(date('now', 'localtime')) - julianday(date(o.created_at)) AS INTEGER) AS days_outstanding
FROM nexopos_orders o
LEFT JOIN nexopos_users u ON u.id = o.customer_id
LEFT JOIN (SELECT order_id, SUM(value) AS paid FROM nexopos_orders_payments GROUP BY order_id) p ON p.order_id = o.id
WHERE o.payment_status IN {_COMPLETED}
"""

DATASET_SQL: dict[str, str] = {
    "sales": f"""
SELECT order_code, sale_date, customer_name, payment_status, total, paid, due, days_outstanding
FROM ({_SALES_BASE})
""",
    "sale_items": f"""
SELECT date(o.created_at) AS sale_date,
       o.code AS order_code,
       {_CUSTOMER_NAME} AS customer_name,
       op.name AS product_name,
       c.name AS category_name,
       op.unit_name AS unit_name,
       op.quantity AS quantity,
       ROUND(op.unit_price, 2) AS unit_price,
       ROUND(op.total_price, 2) AS line_total
FROM nexopos_orders_products op
JOIN nexopos_orders o ON o.id = op.order_id
LEFT JOIN nexopos_users u ON u.id = o.customer_id
LEFT JOIN nexopos_products_categories c ON c.id = op.product_category_id
WHERE o.payment_status IN {_COMPLETED}
""",
    "customer_balances": f"""
SELECT {_CUSTOMER_NAME} AS customer_name,
       u.phone AS phone,
       ROUND(COALESCE(SUM(s.due), 0), 2) AS balance_due,
       ROUND(COALESCE(u.credit_limit_amount, 0), 2) AS credit_limit,
       ROUND(COALESCE(SUM(CASE WHEN s.days_outstanding <= 30 THEN s.due END), 0), 2) AS due_0_30,
       ROUND(COALESCE(SUM(CASE WHEN s.days_outstanding BETWEEN 31 AND 60 THEN s.due END), 0), 2) AS due_31_60,
       ROUND(COALESCE(SUM(CASE WHEN s.days_outstanding > 60 THEN s.due END), 0), 2) AS due_over_60,
       MAX(s.sale_date) AS last_sale_date,
       (COALESCE(u.credit_limit_amount, 0) > 0 AND COALESCE(SUM(s.due), 0) > u.credit_limit_amount) AS over_credit_limit
FROM nexopos_users u
JOIN nexopos_users_roles_relations rr ON rr.user_id = u.id
JOIN nexopos_roles r ON r.id = rr.role_id AND r.namespace = 'nexopos.store.customer'
LEFT JOIN ({_SALES_BASE}) s ON s.customer_id = u.id
GROUP BY u.id
""",
    "stock": """
SELECT p.name AS product_name,
       p.sku AS sku,
       c.name AS category_name,
       un.name AS unit_name,
       q.quantity AS quantity,
       q.low_quantity AS low_stock_level,
       (q.stock_alert_enabled = 1 AND q.quantity <= q.low_quantity) AS is_low_stock,
       ROUND(q.sale_price, 2) AS sale_price
FROM nexopos_products_unit_quantities q
JOIN nexopos_products p ON p.id = q.product_id
JOIN nexopos_units un ON un.id = q.unit_id
LEFT JOIN nexopos_products_categories c ON c.id = p.category_id
WHERE p.stock_management = 'enabled' AND p.type != 'grouped'
""",
    "expiring_stock": """
SELECT pp.name AS product_name,
       un.name AS unit_name,
       pr.name AS purchase_reference,
       date(pp.expiration_date) AS expiry_date,
       CAST(julianday(date(pp.expiration_date)) - julianday(date('now', 'localtime')) AS INTEGER) AS days_to_expiry,
       pp.available_quantity AS quantity_left
FROM nexopos_procurements_products pp
JOIN nexopos_procurements pr ON pr.id = pp.procurement_id
JOIN nexopos_units un ON un.id = pp.unit_id
WHERE pp.expiration_date IS NOT NULL AND pp.available_quantity > 0
""",
    "purchases": f"""
SELECT date(pr.created_at) AS purchase_date,
       {_SUPPLIER_NAME} AS supplier_name,
       pr.invoice_reference AS invoice_reference,
       ROUND(pr.value, 2) AS value,
       pr.payment_status AS payment_status
FROM nexopos_procurements pr
LEFT JOIN nexopos_providers s ON s.id = pr.provider_id
""",
    "supplier_balances": f"""
SELECT {_SUPPLIER_NAME} AS supplier_name,
       ROUND(COALESCE(s.amount_due, 0), 2) AS amount_due,
       ROUND(COALESCE(s.amount_paid, 0), 2) AS amount_paid
FROM nexopos_providers s
""",
}

READ_TABLES = frozenset(
    {
        "nexopos_orders",
        "nexopos_orders_payments",
        "nexopos_orders_products",
        "nexopos_users",
        "nexopos_users_roles_relations",
        "nexopos_roles",
        "nexopos_products",
        "nexopos_products_unit_quantities",
        "nexopos_products_categories",
        "nexopos_units",
        "nexopos_procurements",
        "nexopos_procurements_products",
        "nexopos_providers",
    }
)

# Columns of shared tables that must never be readable, even by a reviewed query.
DENIED_COLUMNS = frozenset(
    {
        ("nexopos_users", "password"),
        ("nexopos_users", "remember_token"),
        ("nexopos_users", "activation_token"),
        ("nexopos_users", "email"),
    }
)

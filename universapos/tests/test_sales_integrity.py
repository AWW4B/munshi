"""Standalone POS integrity regressions; no shared test configuration required.

Run with: .venv/bin/python -m unittest tests/test_sales_integrity.py
The environment currently has no httpx/pytest, so these tests call the router
functions against a temporary SQLite database instead of using TestClient.
"""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from fastapi import HTTPException

from app import db
from app.routers import inventory, reports, sales


class SalesIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir="/tmp/opencode")
        self.path = str(Path(self.temp.name) / "integrity.db")
        self.conn = sqlite3.connect(self.path, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        for _, statements in db.MIGRATIONS:
            for statement in statements:
                db._apply_statement(self.conn, statement)
        self.conn.execute("INSERT INTO roles(id,name) VALUES(1,'owner')")
        self.conn.execute(
            "INSERT INTO users(id,username,password_hash,display_name,role_id,business_id) "
            "VALUES(1,'cashier','x','Cashier',1,1)")
        self.conn.execute("INSERT INTO businesses(id,name) VALUES(1,'One'),(2,'Two')")
        self.conn.execute(
            "INSERT INTO customers(id,name,business_id) VALUES(1,'Local',1),(2,'Other',2)")
        self.conn.execute(
            "INSERT INTO suppliers(id,name,business_id) VALUES(1,'Local',1),(2,'Other',2)")
        self.conn.execute(
            "INSERT INTO products(id,name,sku,sale_price,cost_price,tax_percent,stock_qty,"
            "business_id) VALUES(1,'Product','P',10,4,10,20,1)")
        self.user = {"id": 1, "business_id": 1, "role": "owner"}
        self.old_biz = sales.biz_id, inventory.biz_id, reports.biz_id
        sales.biz_id = inventory.biz_id = reports.biz_id = lambda user: 1

    def tearDown(self):
        sales.biz_id, inventory.biz_id, reports.biz_id = self.old_biz
        self.conn.close()
        self.temp.cleanup()

    def assert_bad_request(self, fn, *args, **kwargs):
        with self.assertRaises(HTTPException) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.status_code, 400)

    def stock(self):
        return self.conn.execute(
            "SELECT stock_qty FROM products WHERE id=1").fetchone()[0]

    def make_sale(self, qty=1, paid=10, **extra):
        payload = {"items": [{"product_id": 1, "qty": qty}],
                   "payments": [{"amount": paid}], **extra}
        return sales.create_sale(payload, self.user, self.conn, idempotency_key="")

    def test_checkout_aggregates_duplicates_validates_and_replays(self):
        payload = {
            "customer_id": 1,
            "items": [{"product_id": 1, "qty": 2},
                      {"product_id": 1, "qty": 1}],
            "discount": 1,
            "payments": [{"amount": 32}],
        }
        sale = sales.create_sale(payload, self.user, self.conn,
                                 idempotency_key="checkout-1")
        self.assertEqual(sale["total"], 31.9)
        self.assertEqual(sale["tax"], 2.9)
        self.assertEqual(len(sale["items"]), 1)
        self.assertEqual(sale["items"][0]["qty"], 3)
        self.assertEqual(self.stock(), 17)
        self.assertEqual(sales.create_sale(payload, self.user, self.conn,
                                           idempotency_key="checkout-1"), sale)
        self.assertEqual(self.stock(), 17)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 1)

        bad_customer = dict(payload, customer_id=2)
        self.assert_bad_request(sales.create_sale, bad_customer, self.user, self.conn,
                                idempotency_key="checkout-other")
        for value in (float("nan"), float("inf"), -1, True):
            bad = {"items": [{"product_id": 1, "qty": value}],
                   "payments": [{"amount": 1}]}
            self.assert_bad_request(sales.create_sale, bad, self.user, self.conn,
                                    idempotency_key="")
        oversell = {"items": [{"product_id": 1, "qty": 11},
                              {"product_id": 1, "qty": 10}],
                    "payments": [{"amount": 200}]}
        self.assert_bad_request(sales.create_sale, oversell, self.user, self.conn,
                                idempotency_key="")
        self.assertEqual(self.stock(), 17)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0], 1)

    def test_partial_payment_is_capped_and_idempotent(self):
        sale = self.make_sale(paid=5, allow_partial=True)
        self.assertEqual(sale["status"], "partial")
        payload = {"amount": 3, "method": "cash"}
        result = sales.add_payment(sale["id"], payload, self.user, self.conn,
                                   idempotency_key="payment-1")
        self.assertEqual(result["paid"], 8)
        self.assertEqual(sales.add_payment(sale["id"], payload, self.user, self.conn,
                                           idempotency_key="payment-1"), result)
        self.assert_bad_request(sales.add_payment, sale["id"], {"amount": 4},
                                self.user, self.conn, idempotency_key="")
        result = sales.add_payment(sale["id"], {"amount": 3}, self.user, self.conn,
                                   idempotency_key="")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["balance"], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM payments WHERE sale_id=? AND amount=3",
            (sale["id"],)).fetchone()[0], 2)

    def test_duplicate_return_lines_exact_refund_and_void_restock(self):
        sale = self.make_sale(qty=3, paid=32, discount=1)
        item_id = sale["items"][0]["id"]
        returned = sales.return_sale(
            sale["id"], {"items": [{"sale_item_id": item_id, "qty": 1},
                                   {"sale_item_id": item_id, "qty": 1}]},
            self.user, self.conn, idempotency_key="return-1")
        self.assertEqual(returned["subtotal"], -19.33)
        self.assertEqual(returned["tax"], -1.93)
        self.assertEqual(returned["total"], -21.26)
        self.assertEqual(self.stock(), 19)
        self.assertEqual(sales.return_sale(
            sale["id"], {"items": [{"sale_item_id": item_id, "qty": 1},
                                   {"sale_item_id": item_id, "qty": 1}]},
            self.user, self.conn, idempotency_key="return-1"), returned)
        self.assert_bad_request(
            sales.return_sale, sale["id"],
            {"items": [{"sale_item_id": item_id, "qty": 2}]},
            self.user, self.conn, idempotency_key="")
        sales.void_sale(sale["id"], self.user, self.conn)
        # Two units were restocked by the return; void adds only the third.
        self.assertEqual(self.stock(), 20)
        self.assert_bad_request(sales.void_sale, sale["id"], self.user, self.conn)

    def test_refund_cannot_exceed_amount_collected(self):
        sale = self.make_sale(qty=1, paid=5, allow_partial=True)
        self.assert_bad_request(
            sales.return_sale, sale["id"],
            {"items": [{"sale_item_id": sale["items"][0]["id"], "qty": 1}]},
            self.user, self.conn, idempotency_key="")
        self.assertEqual(self.stock(), 19)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM sales WHERE returned_for=?", (sale["id"],)
        ).fetchone()[0], 0)

    def test_inventory_tenant_checks_atomic_stock_and_purchase_replay(self):
        self.assert_bad_request(inventory.create_purchase,
                                {"supplier_id": 2, "items": [
                                    {"product_id": 1, "qty": 1}]},
                                self.user, self.conn, idempotency_key="")
        self.assert_bad_request(inventory.adjust,
                                {"product_id": 1, "qty": -100}, self.user, self.conn)
        self.assert_bad_request(inventory.adjust,
                                {"product_id": 1, "qty": float("nan")},
                                self.user, self.conn)
        self.assertEqual(self.stock(), 20)
        payload = {"supplier_id": 1,
                   "items": [{"product_id": 1, "qty": 2, "cost_price": "4.25"}]}
        purchase = inventory.create_purchase(payload, self.user, self.conn,
                                             idempotency_key="purchase-1")
        self.assertEqual(purchase["total"], 8.5)
        self.assertEqual(inventory.create_purchase(
            payload, self.user, self.conn, idempotency_key="purchase-1"), purchase)
        self.assertEqual(self.stock(), 22)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM purchases").fetchone()[0], 1)

    def test_reports_net_returns_exclude_tax_from_profit_and_uncap_outstanding(self):
        sale = self.make_sale(qty=2, paid=5, allow_partial=True)
        sales.add_payment(sale["id"], {"amount": 17}, self.user, self.conn,
                          idempotency_key="")
        sales.return_sale(
            sale["id"], {"items": [{"sale_item_id": sale["items"][0]["id"], "qty": 1}]},
            self.user, self.conn, idempotency_key="")
        summary = reports.summary("", "", self.user, self.conn)
        self.assertEqual(summary["revenue"], 11)
        self.assertEqual(summary["tax"], 1)
        self.assertEqual(summary["cost_of_goods"], 4)
        self.assertEqual(summary["gross_profit"], 6)
        product = reports.by_product("", "", 50, self.user, self.conn)["items"][0]
        self.assertEqual(product["profit"], 6)

        self.conn.execute("SAVEPOINT bulk_outstanding")
        for index in range(501):
            self.conn.execute(
                "INSERT INTO sales(receipt_no,business_id,total,paid,status,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (f"BULK-{index}", 1, 2, 1, "partial", "2026-01-01 00:00:00"))
        self.conn.execute("RELEASE bulk_outstanding")
        outstanding = reports.outstanding(self.user, self.conn)
        self.assertEqual(len(outstanding["items"]), 500)
        self.assertEqual(outstanding["count"], 501)
        self.assertEqual(outstanding["total_outstanding"], 501)


if __name__ == "__main__":
    unittest.main()

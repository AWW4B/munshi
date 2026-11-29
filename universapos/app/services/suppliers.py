"""What the shop owes suppliers. The ledger is the record; ``suppliers.balance`` is its total.

A positive entry is money the shop owes, a negative one reduces it (payment or return).
"""
from fastapi import HTTPException

from ..db import shop_now
from .money import db_number, money


def find(conn, business_id, supplier_id, lock=False, active=False) -> dict:
    if lock:  # take the write lock before reading what is owed
        conn.execute("UPDATE suppliers SET balance=balance WHERE id=? AND business_id=?", (supplier_id, business_id))
    row = conn.execute(
        "SELECT id, name, balance, is_archived FROM suppliers WHERE id=? AND business_id=?",
        (supplier_id, business_id)).fetchone()
    if not row or (active and row["is_archived"]):
        raise HTTPException(400, "Choose a supplier of this shop.")
    return dict(row)


def post(conn, business_id, supplier_id, purchase_id, entry_type, amount, user_id, note="", method=None):
    conn.execute(
        "INSERT INTO supplier_ledger(business_id,supplier_id,purchase_id,entry_type,amount,note,user_id,created_at,method) "
        "VALUES(?,?,?,?,?,?,?,?,?)",
        (business_id, supplier_id, purchase_id, entry_type, db_number(money(amount)), note, user_id, shop_now(), method))
    conn.execute(
        "UPDATE suppliers SET balance=ROUND(COALESCE(balance,0)+?,2), updated_at=? WHERE id=? AND business_id=?",
        (db_number(money(amount)), shop_now(), supplier_id, business_id))

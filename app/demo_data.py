"""A full sample shop for trying the app: 60 products in 8 groups, customers (some owe money), suppliers, 45 days of
sales, buying, expenses and other income. It goes through the same routes the screens use, so every total is
real, and then dates the records back over the last 45 days. Loaded into an empty business only."""
import datetime as dt
import random

from .db import shop_now
from .routers import expenses, inventory, sales, trade

GROUPS = {
    "Grocery": [("Basmati Rice 5kg", 1450, 1650), ("Sella Rice 5kg", 1300, 1480), ("Wheat Flour 10kg", 1250, 1400), ("Sugar 1kg", 135, 160),
                ("Lentils Masoor 1kg", 280, 330), ("Chickpeas 1kg", 300, 350), ("Cooking Oil 1L", 520, 580), ("Sunflower Oil 3L", 980, 1120)],
    "Beverages": [("Green Tea 250g", 420, 560), ("Black Tea 450g", 650, 780), ("Cola 1.5L", 130, 160), ("Juice Pack 1L", 190, 230),
                  ("Mineral Water 1.5L", 60, 80), ("Milk Pack 1L", 220, 250), ("Instant Coffee 100g", 700, 850)],
    "Snacks": [("Potato Chips Large", 90, 120), ("Salted Biscuits", 45, 60), ("Chocolate Bar", 70, 100), ("Peanuts 200g", 110, 140),
               ("Wafers Pack", 40, 55), ("Dates 500g", 480, 560), ("Candy Jar", 250, 320)],
    "Household": [("Washing Powder 1kg", 360, 430), ("Dish Soap 500ml", 150, 190), ("Floor Cleaner 1L", 260, 320), ("Tissue Box", 90, 120),
                  ("Garbage Bags 30", 140, 180), ("Light Bulb LED", 220, 290), ("Matchbox 10", 35, 50)],
    "Personal care": [("Bath Soap", 85, 110), ("Shampoo 200ml", 340, 420), ("Toothpaste 150g", 190, 240), ("Toothbrush", 70, 100),
                      ("Hand Wash 250ml", 160, 210), ("Face Cream 50g", 280, 360), ("Razor Pack", 120, 170)],
    "Stationery": [("Notebook A4", 90, 140), ("Ballpoint Pen", 15, 30), ("Pencil Box", 110, 160), ("Marker Set", 180, 240),
                   ("Glue Stick", 40, 60), ("Stapler", 190, 260), ("Calculator", 650, 850)],
    "Dairy and eggs": [("Eggs Dozen", 290, 340), ("Butter 200g", 360, 420), ("Yogurt 1kg", 210, 250), ("Cheese Slices", 340, 400), ("Cream 200ml", 190, 230)],
    "Frozen and bakery": [("Bread Loaf", 100, 130), ("Frozen Paratha 5", 280, 340), ("Nuggets 500g", 640, 760), ("Ice Cream Tub", 520, 620), ("Cake Rusk", 130, 170)],
}
CUSTOMERS = ["Ahmed Traders", "Fatima Stores", "Bilal Ahmed", "Sana Malik", "Usman Ali", "Hina Khan", "Zubair Hussain", "Ayesha Siddiqui", "Kamran Raza",
             "Nadia Farooq", "Imran Shah", "Saima Bibi", "Tariq Mehmood", "Rabia Noor", "Faisal Iqbal", "Mariam Yousaf", "Hassan Butt", "Sadia Aslam",
             "Junaid Anwar", "Komal Rashid", "Asif Mirza", "Shazia Perveen", "Waqar Younis", "Noman Saeed"]
SUPPLIERS = ["Metro Wholesale", "Al-Fatah Distributors", "City Foods", "Karachi Traders", "Punjab Dairy Supply", "Star Stationers", "CleanCo Household", "Fresh Bakers"]
EXPENSES = [("Rent", 45000), ("Electricity", 12500), ("Salaries", 60000), ("Transport", 3500), ("Shop supplies", 2200), ("Internet", 3000), ("Repairs", 4500), ("Tea and snacks", 800)]


def load(conn, user, biz):
    rng = random.Random(11)
    now = dt.datetime.now().replace(microsecond=0)
    ids = []
    for group, rows in GROUPS.items():
        cat = conn.execute("INSERT INTO categories(name, business_id, created_at) VALUES(?,?,?)", (group, biz, shop_now())).lastrowid
        for name, cost, price in rows:
            ids.append((conn.execute(
                "INSERT INTO products(name, sku, category_id, cost_price, sale_price, stock_qty, min_stock, business_id, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (name, f"P-{len(ids) + 1:03d}", cat, cost, price, 0, rng.choice((5, 10, 15)), biz, shop_now())).lastrowid, price, cost))
    customers = [conn.execute("INSERT INTO customers(name, phone, business_id, created_at) VALUES(?,?,?,?)",
                              (name, f"03{rng.randint(0, 4)}{rng.randint(0, 9)}-{rng.randint(1000000, 9999999)}", biz, shop_now())).lastrowid for name in CUSTOMERS]
    suppliers = [conn.execute("INSERT INTO suppliers(name, phone, business_id, created_at) VALUES(?,?,?,?)",
                              (name, f"042-{rng.randint(3000000, 9999999)}", biz, shop_now())).lastrowid for name in SUPPLIERS]

    def back(table, where, value, when):
        conn.execute(f"UPDATE {table} SET created_at=? WHERE {where}", (when,) + value)

    # stock arrives in a few purchases, the first ones a month and a half ago; a handful of products are left low or out
    for n in range(0, len(ids), 8):
        chunk = ids[n:n + 8]
        made = inventory.create_purchase(
            {"supplier_id": suppliers[(n // 8) % len(suppliers)], "items": [{"product_id": p, "qty": rng.randint(70, 120), "cost_price": c} for p, _, c in chunk],
             "paid": 0 if n % 16 == 8 else round(sum(c * 95 for _, _, c in chunk) * 0.3)}, user, conn, "")
        when = (now - dt.timedelta(days=46 - n // 8)).strftime("%Y-%m-%d %H:%M:%S")
        back("purchases", "id=?", (made.get("id"),), when) if made.get("id") else None
    trade.open_shift({"opening_float": 5000}, user, conn)
    conn.execute("UPDATE shifts SET opened_at=? WHERE status='open' AND user_id=?", ((now - dt.timedelta(days=47)).strftime("%Y-%m-%d %H:%M:%S"), user["id"]))

    count = 0
    for day in range(45, -1, -1):
        date = now - dt.timedelta(days=day)
        for _ in range(rng.randint(4, 9) + (3 if date.weekday() in (4, 5) else 0)):
            lines = [{"product_id": p, "qty": rng.randint(1, 4)} for p, _, _ in rng.sample(ids, rng.randint(1, 5))]
            total = sum(next(price for p, price, _ in ids if p == line["product_id"]) * line["qty"] for line in lines)
            payload = {"items": lines, "payments": [{"method": "cash", "amount": total}]}
            if rng.random() < 0.18:  # udhaar: part or none is paid
                payload.update(customer_id=rng.choice(customers), allow_partial=True, over_limit=True)
                payload["payments"] = [{"method": "cash", "amount": round(total * rng.choice((0, 0, 0.4)))}] if rng.random() < .5 else []
            elif rng.random() < 0.5:
                payload["customer_id"] = rng.choice(customers)
            try:
                made = sales.create_sale(payload, user, conn, "")
            except Exception:  # a sale the shop's own rules refuse is skipped
                continue
            sid = made.get("id") or made.get("sale", {}).get("id")
            if not sid:
                continue
            when = date.replace(hour=rng.randint(9, 21), minute=rng.randint(0, 59), second=0).strftime("%Y-%m-%d %H:%M:%S")
            if when > now.strftime("%Y-%m-%d %H:%M:%S"):
                when = now.strftime("%Y-%m-%d %H:%M:%S")
            back("sales", "id=?", (sid,), when)
            back("payments", "sale_id=?", (sid,), when)
            back("stock_movements", "ref_table='sales' AND ref_id=?", (sid,), when)
            count += 1
        if day % 30 == 29 or day == 1:
            for category, amount in EXPENSES[:3]:
                made = expenses.create_expense({"category": category, "amount": amount, "note": "Monthly"}, user, conn)
                back("expenses", "id=?", (made["id"],), date.strftime("%Y-%m-%d 10:00:00"))
        if day % 6 == 0:
            category, amount = rng.choice(EXPENSES[3:])
            made = expenses.create_expense({"category": category, "amount": amount, "note": "Shop"}, user, conn)
            back("expenses", "id=?", (made["id"],), date.strftime("%Y-%m-%d 15:00:00"))
    for source, amount in (("Shelf rent", 7500), ("Delivery fees", 2400)):
        made = trade.add_income({"amount": amount, "source": source}, user, conn, "")
        back("other_income", "id=?", (made["id"],), (now - dt.timedelta(days=9)).strftime("%Y-%m-%d 12:00:00"))
    return {"products": len(ids), "customers": len(customers), "suppliers": len(suppliers), "sales": count}

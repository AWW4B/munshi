"""Setup readiness: first-run status, demo data and a full business package
(database + uploaded files + settings) for migration between machines."""
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import zipfile

from fastapi import APIRouter, Body, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse

from ..db import atomic, get_db, get_setting, set_setting, shop_now, DATA_DIR, FILES_DIR, BACKEND, connect
from ..app_map import ABOUT, screen
from .. import agent_tools, roman
from ..security import role_of
from .. import audit
from ..routers.deps import current_user, owner_only, backup_admin, biz_id
from .backup import (MAX_PACKAGE_UPLOAD_BYTES, extract_package,
                     restore_validated_database, sqlite_online_snapshot)

router = APIRouter(prefix="/api/setup", tags=["setup"])
SETUP_STEPS = ("shop", "payments", "data", "finish")


def _progress(conn, business: int) -> dict:
    """What setup has been completed. A shop that was already working before the wizard existed is not asked again."""
    saved = get_setting(conn, f"tenant:{business}:setup", "")
    if saved:
        done = [s for s in json.loads(saved) if s in SETUP_STEPS]
    else:
        used = conn.execute("SELECT 1 FROM products WHERE business_id=? UNION ALL SELECT 1 FROM sales WHERE business_id=? LIMIT 1",
                            (business, business)).fetchone()
        done = list(SETUP_STEPS) if used else []
    return {"done": done, "finished": "finish" in done}


@router.get("/progress")
def setup_progress(user=Depends(owner_only), conn=Depends(get_db)):
    return _progress(conn, biz_id(user))


@router.post("/progress")
def complete_step(payload: dict = Body(...), user=Depends(owner_only), conn=Depends(get_db)):
    business, step = biz_id(user), str(payload.get("step"))
    if step not in SETUP_STEPS:
        raise HTTPException(400, "Unknown setup step.")
    done = _progress(conn, business)["done"]
    if step == "finish" and not set(SETUP_STEPS[:-1]) <= set(done):
        raise HTTPException(400, "Complete the earlier steps first.")
    if step == "shop" and not get_setting(conn, f"tenant:{business}:currency", "").strip():
        raise HTTPException(400, "Save the shop name and currency first.")
    set_setting(conn, f"tenant:{business}:setup", json.dumps(sorted({*done, step}, key=SETUP_STEPS.index)))
    return _progress(conn, business)


@router.get("/help")
def screen_help(path: str, user=Depends(current_user), conn=Depends(get_db)):
    """The tip for one screen, only for a role that may open it."""
    found = screen(path)
    if not found or role_of(user) not in found["roles"]:
        return {"screen": None}
    style = agent_tools.reply_style(conn, user)
    say = (lambda text: text) if style == "en" else roman.tr
    return {"style": style, "screen": {"name": found["name"], "what": say(found["what"]), "about": say(ABOUT[found["path"]]),
                                       "controls": {label: say(meaning) for label, meaning in found["controls"].items()}}}


@router.get("/status")
def setup_status(user=Depends(current_user), conn=Depends(get_db)):
    biz = biz_id(user)
    products = conn.execute(
        "SELECT COUNT(*) c FROM products WHERE business_id=? AND "
        "is_archived=0", (biz,)).fetchone()["c"]
    sales = conn.execute(
        "SELECT COUNT(*) c FROM sales WHERE business_id=?",
        (biz,)).fetchone()["c"]
    lists = conn.execute(
        "SELECT COUNT(*) c FROM bb_tables WHERE business_id=? AND "
        "is_archived=0", (biz,)).fetchone()["c"]
    return {"first_run": products == 0 and sales == 0,
            "products": products, "sales": sales, "custom_lists": lists}


@router.post("/demo-data")
@atomic
def load_demo_data(user=Depends(owner_only), conn=Depends(get_db)):
    """Seed a realistic sample: products, customers, sales, an expense.
    Refuses when the business already has products."""
    biz = biz_id(user)
    if conn.execute("SELECT COUNT(*) c FROM products WHERE business_id=?",
                    (biz,)).fetchone()["c"]:
        raise HTTPException(400, "This business already has products. "
                                 "Demo data is only loaded into an empty one.")
    demo_products = [
        ("Basmati Rice 5kg", "GRC-001", 1450, 1650, 40, 5),
        ("Sunflower Oil 3L", "GRC-002", 980, 1120, 35, 5),
        ("Green Tea 250g", "BEV-010", 420, 560, 60, 10),
        ("Notebook A4", "STA-101", 90, 140, 120, 20),
        ("Ballpoint Pen", "STA-102", 15, 30, 300, 50),
    ]
    pids = []
    for name, sku, cost, price, qty, minq in demo_products:
        cur = conn.execute(
            "INSERT INTO products(name, sku, cost_price, sale_price, "
            "stock_qty, min_stock, business_id, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (name, sku, cost, price, qty, minq, biz, shop_now()))
        pids.append(cur.lastrowid)
    cust_ids = []
    for name, phone in [("Ahmed Traders", "0300-1112223"),
                        ("Fatima Stores", "0301-4445556"),
                        ("Walk-in Customer", "")]:
        cur = conn.execute(
            "INSERT INTO customers(name, phone, business_id, created_at) "
            "VALUES(?,?,?,?)", (name, phone, biz, shop_now()))
        cust_ids.append(cur.lastrowid)
    # a handful of completed sales spread over the last 5 days
    import random
    random.seed(7)
    now = dt.datetime.now()
    n_sales = 0
    for day in range(5, 0, -1):
        for _ in range(random.randint(1, 3)):
            when = (now - dt.timedelta(days=day,
                                       hours=random.randint(0, 6))).strftime(
                "%Y-%m-%d %H:%M:%S")
            pid = random.choice(pids)
            prod = conn.execute("SELECT * FROM products WHERE id=?",
                                (pid,)).fetchone()
            qty = random.randint(1, 4)
            line = round(prod["sale_price"] * qty, 2)
            n = conn.execute(
                "SELECT value FROM counters WHERE name='receipt'").fetchone()
            n = (n["value"] + 1) if n else 1
            conn.execute(
                "INSERT INTO counters(name,value) VALUES('receipt',?) "
                "ON CONFLICT(name) DO UPDATE SET value=excluded.value", (n,))
            cur = conn.execute(
                "INSERT INTO sales(receipt_no, customer_id, user_id, "
                "business_id, subtotal, discount, tax, total, paid, "
                "change_due, status, created_at) "
                "VALUES(?,?,?,?,?,0,0,?,?,?,'completed',?)",
                (f"INV-{n:06d}", random.choice(cust_ids), user["id"], biz,
                 line, line, line, 0, when))
            sid = cur.lastrowid
            conn.execute(
                "INSERT INTO sale_items(sale_id, product_id, name_snapshot, "
                "qty, unit_price, discount, tax, total) "
                "VALUES(?,?,?,?,?,?,0,?)",
                (sid, pid, prod["name"], qty, prod["sale_price"], 0, line))
            conn.execute(
                "INSERT INTO payments(sale_id, method, amount, reference, "
                "created_at) VALUES(?,'cash',?,'',?)", (sid, line, when))
            conn.execute(
                "INSERT INTO stock_movements(product_id, qty, reason, "
                "ref_table, ref_id, user_id, created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (pid, -qty, "sale", "sales", sid, user["id"], when))
            n_sales += 1
    conn.execute(
        "INSERT INTO expenses(business_id, category, amount, note, created_at)"
        " VALUES(?,?,?,?,?)",
        (biz, "Utilities", 3500, "Demo electricity bill", shop_now()))
    audit.log(conn, user["id"], "demo_data", "business", biz,
              {"products": len(demo_products), "sales": n_sales})
    return {"ok": True, "products": len(demo_products), "sales": n_sales,
            "customers": len(cust_ids)}

# PART2


@router.get("/package")
def export_package(user=Depends(backup_admin), conn=Depends(get_db)):
    """Platform-only export of the global database, files and settings."""
    if BACKEND != "sqlite":
        raise HTTPException(400, "Package export is only available for SQLite.")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.TemporaryDirectory(prefix=".package-export-",
                                            dir=str(DATA_DIR))
    root = Path(temporary.name)
    snapshot = root / "universapos.db"
    package = root / "package.zip"
    try:
        sqlite_online_snapshot(snapshot)
        settings = {r["key"]: r["value"]
                    for r in conn.execute("SELECT key, value FROM settings")}
        with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(snapshot, "universapos.db")
            if FILES_DIR.exists():
                for source in FILES_DIR.rglob("*"):
                    # Never follow a filesystem link outside the upload root.
                    if source.is_symlink() or not source.is_file():
                        continue
                    archive.write(source, f"files/{source.relative_to(FILES_DIR)}")
            archive.writestr("settings.json", json.dumps(settings, indent=2))
            archive.writestr("manifest.json", json.dumps(
                {"exported_at": shop_now(), "format": 1}))
    except Exception:
        temporary.cleanup()
        raise
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    audit.log(conn, user["id"], "package_export", "business", biz_id(user), {})

    def chunks():
        try:
            with open(package, "rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    yield chunk
        finally:
            temporary.cleanup()

    return StreamingResponse(
        chunks(), media_type="application/zip",
        headers={"Content-Disposition":
                 f'attachment; filename="universapos-package-{stamp}.zip"'})


@router.post("/package/restore")
async def restore_package(file: UploadFile = File(...),
                          user=Depends(backup_admin)):
    """Stream, validate and stage a global package before atomic DB recovery."""
    if BACKEND != "sqlite":
        raise HTTPException(400, "Package restore is only available for SQLite.")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.TemporaryDirectory(prefix=".package-restore-",
                                            dir=str(DATA_DIR))
    root = Path(temporary.name)
    package = root / "upload.zip"
    total = 0
    try:
        with open(package, "xb") as out:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_PACKAGE_UPLOAD_BYTES:
                    raise HTTPException(413, "Package upload is too large.")
                out.write(chunk)
        await file.close()
        database, uploaded = extract_package(package, root / "expanded")

        # Resolve every final file path before replacing any live state. This
        # also prevents a pre-existing symlinked directory escaping files/.
        destinations = []
        files_root = FILES_DIR.resolve()
        for staged, relative in uploaded:
            destination = (DATA_DIR / Path(*relative.parts)).resolve(strict=False)
            if files_root not in destination.parents:
                raise ValueError("Unsafe uploaded-file destination")
            destinations.append((staged, destination))

        safety = restore_validated_database(database)
        for staged, destination in destinations:
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged, destination)
        restored_files = len(destinations)
    except HTTPException:
        raise
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise HTTPException(400, str(exc))
    finally:
        await file.close()
        temporary.cleanup()

    # Audit the restored (new) database. A logging failure must not invite a
    # second restore attempt after the atomic replacement already succeeded.
    try:
        conn = connect()
        try:
            audit.log(conn, user["id"], "package_restore", "business",
                      biz_id(user), {"files": restored_files,
                                     "safety_backup": safety})
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass
    return {"ok": True, "files_restored": restored_files,
            "safety_backup": safety, "restart_required": True}

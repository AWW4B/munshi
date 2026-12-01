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
from .. import agent_tools, demo_data, roman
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
    """Seed a full sample shop: products, customers, suppliers, 45 days of sales, buying, expenses.
    Refuses when the business already has products."""
    biz = biz_id(user)
    if conn.execute("SELECT COUNT(*) c FROM products WHERE business_id=?",
                    (biz,)).fetchone()["c"]:
        raise HTTPException(400, "This business already has products. "
                                 "Demo data is only loaded into an empty one.")
    result = demo_data.load(conn, user, biz)
    audit.log(conn, user["id"], "demo_data", "business", biz, result)
    return {"ok": True, **result}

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


async def _install_package(file: UploadFile):
    """Stream, validate and stage a package, then replace the database. Returns (files restored, safety copy name)."""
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
        return len(destinations), safety
    except HTTPException:
        raise
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise HTTPException(400, str(exc))
    finally:
        await file.close()
        temporary.cleanup()


@router.post("/package/restore")
async def restore_package(file: UploadFile = File(...),
                          user=Depends(backup_admin)):
    """Stream, validate and stage a global package before atomic DB recovery."""
    restored_files, safety = await _install_package(file)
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


@router.post("/package/first-import")
async def first_import(file: UploadFile = File(...)):
    """First launch of the Shop PC only: bring in a shop file instead of creating a new shop. Refused once a shop exists."""
    if not os.environ.get("POS_LOCAL"):
        raise HTTPException(404, "Not found")
    conn = connect()
    try:
        if conn.execute("SELECT 1 FROM businesses WHERE id<>1 LIMIT 1").fetchone():
            raise HTTPException(409, "This computer already has a shop.")
    finally:
        conn.close()
    restored_files, _ = await _install_package(file)
    return {"ok": True, "files_restored": restored_files}

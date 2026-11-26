"""Custom fields on core tables (Customers, Products, Suppliers, Sales)."""
from fastapi import APIRouter, Body, Depends, HTTPException

from ..db import get_db
from .. import cfields as CF
from ..builder import BuilderError
from ..routers.deps import current_user, owner_only

router = APIRouter(prefix="/api/cfields", tags=["cfields"])


def _check_core(core_table: str):
    if core_table not in CF.CORE_CF_TABLES:
        raise HTTPException(400, "Custom fields are only available on "
                                 + ", ".join(CF.CF_LABELS.values()) + ".")


@router.get("/{core_table}")
def list_cfields(core_table: str, user=Depends(current_user),
                 conn=Depends(get_db)):
    _check_core(core_table)
    return {"core_table": core_table,
            "fields": [CF.cfield_dict(f) for f in CF.cfields_for(conn, core_table)]}


@router.post("/{core_table}")
def add_cfield(core_table: str, payload: dict = Body(...),
               user=Depends(owner_only), conn=Depends(get_db)):
    _check_core(core_table)
    fid = CF.add_cfield(conn, user["id"], core_table, payload)
    f = conn.execute("SELECT * FROM cfields WHERE id=?", (fid,)).fetchone()
    return CF.cfield_dict(f)


@router.post("/{cfield_id}/archive")
def archive_cfield(cfield_id: int, user=Depends(owner_only),
                   conn=Depends(get_db)):
    CF.archive_cfield(conn, user["id"], cfield_id)
    return {"ok": True}

"""Business template API: owner-only one-click starter structures."""
from fastapi import APIRouter, Depends, HTTPException

from ..db import get_db
from .. import templates as templates_mod
from ..routers.deps import current_user, owner_only, biz_id

router = APIRouter(prefix="/api/templates", tags=["templates"])


@router.get("")
def list_templates(user=Depends(current_user)):
    return {"templates": templates_mod.template_summaries()}


@router.post("/{key}/apply")
def apply(key: str, user=Depends(owner_only), conn=Depends(get_db)):
    try:
        result = templates_mod.apply_template(conn, user["id"], biz_id(user),
                                              key)
    except KeyError:
        raise HTTPException(404, "Template not found")
    return result

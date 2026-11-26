"""File/image uploads for builder `image` and `file` fields.

Storage: files live on disk under data/files/ with random hex names (the
original filename is never used as a path), served back through an
authenticated endpoint. Allowed types are allowlisted and size-capped.
"""
import os
from pathlib import Path
import re
import tempfile
import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import FileResponse

from ..db import FILES_DIR
from ..routers.deps import current_user, biz_id

router = APIRouter(tags=["uploads"])

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_SAFE_NAME = re.compile(
    r"^(?:(?P<biz>[1-9][0-9]*)_)?[0-9a-f]{32}\.(?:png|jpg|jpeg|gif|webp|pdf)$")

_MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".pdf": "application/pdf",
}

# magic-byte signatures: the declared extension must match the real content
_MAGIC = (
    (b"\x89PNG\r\n\x1a\n", {".png"}),
    (b"\xff\xd8\xff", {".jpg", ".jpeg"}),
    (b"GIF87a", {".gif"}), (b"GIF89a", {".gif"}),
    (b"RIFF", {".webp"}),          # WEBP: RIFF....WEBP
    (b"%PDF-", {".pdf"}),
)


def _content_matches(ext: str, data: bytes) -> bool:
    for magic, exts in _MAGIC:
        if data.startswith(magic):
            if ext in exts:
                if ext == ".webp" and data[8:12] != b"WEBP":
                    return False
                return True
            return False
    return False


@router.post("/api/uploads")
async def upload_file(file: UploadFile = File(...),
                      user=Depends(current_user)):
    original = (file.filename or "upload")[:255]
    ext = ("." + original.rsplit(".", 1)[-1]).lower() if "." in original else ""
    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise HTTPException(400, f"File type '{ext or original}' is not "
                                 f"allowed. Allowed: {allowed}")
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    descriptor, tmp_name = tempfile.mkstemp(prefix=".upload-", dir=str(FILES_DIR))
    tmp = Path(tmp_name)
    total = 0
    signature = bytearray()
    try:
        with os.fdopen(descriptor, "wb") as out:
            while chunk := await file.read(64 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Files are limited to 10 MB.")
                if len(signature) < 16:
                    signature.extend(chunk[:16 - len(signature)])
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if not total:
            raise HTTPException(400, "The file is empty.")
        if not _content_matches(ext, bytes(signature)):
            raise HTTPException(400, "The file's contents do not match its "
                                     "declared type.")
        # The tenant id in the unguessable name provides ownership in the
        # legacy schema, which has no upload metadata table.
        name = f"{biz_id(user)}_{uuid.uuid4().hex}{ext}"
        os.replace(tmp, FILES_DIR / name)
    finally:
        await file.close()
        tmp.unlink(missing_ok=True)
    return {"url": f"/api/files/{name}", "name": original, "size": total}


@router.get("/api/files/{name}")
def get_file(name: str, user=Depends(current_user)):
    match = _SAFE_NAME.fullmatch(name)
    if not match:
        raise HTTPException(400, "Invalid file name.")
    # Legacy unscoped names belong only to the original single-shop tenant.
    owner_biz = int(match.group("biz") or 1)
    if owner_biz != biz_id(user):
        raise HTTPException(404, "File not found.")
    path = FILES_DIR / name
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "File not found.")
    ext = path.suffix
    return FileResponse(str(path), media_type=_MEDIA_TYPES.get(ext))

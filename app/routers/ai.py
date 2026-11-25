"""Optional, tenant-isolated AI assistant integration.

The standalone engine is available only for SQLite. Every request supplies its
own database path and credentials; no tenant key or DB path is written into
process-global AI configuration. Physical TEMP views and the SQL authorizer in
pos-ai provide isolation independently of the LLM prompt.
"""
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import audit, db as app_db
from ..db import BACKEND, get_db, get_setting, set_setting
from ..security import role_of
from .deps import biz_id, current_user, owner_only

POS_AI_DIR = Path(__file__).resolve().parents[3] / "pos-ai"
if POS_AI_DIR.is_dir() and str(POS_AI_DIR) not in sys.path:
    sys.path.insert(0, str(POS_AI_DIR))

KEY_SETTING = "openai_api_key"
logger = logging.getLogger("universapos.ai")
router = APIRouter(prefix="/api/ai", tags=["ai"])

# Cashiers can ask operational questions, not questions about costs, profit,
# users, credentials or platform data. Owners/managers use the engine's default
# deny-list, which already excludes all system/authentication tables.
CASHIER_TABLES = {
    "businesses", "products", "categories", "units", "customers", "sales",
    "payments", "stock_movements", "shifts",
}


def _engine():
    try:
        from pos_ai import config as pos_ai_config
        from pos_ai import pipeline as pos_ai_pipeline
    except ImportError:
        return None
    if BACKEND != "sqlite":
        return None
    # Analytics are installation-local. This path is fixed for the process,
    # unlike credentials and tenant scope, which remain request-local.
    pos_ai_config.ANALYTICS_PATH = app_db.DATA_DIR / "ai_analytics.jsonl"
    return pos_ai_pipeline, pos_ai_config


def _enabled(conn) -> bool:
    env = os.getenv("AI_ENABLED")
    if env is not None:
        return env.strip().lower() in {"1", "true", "yes", "on"}
    return str(get_setting(conn, "ai_enabled", "0")).strip().lower() in {
        "1", "true", "yes", "on"}


def _api_key(conn, cfg, business_id: int) -> str:
    # A deployment key is shared intentionally by the operator. Otherwise each
    # business can use only its own key; another tenant's setting is invisible.
    configured = (os.getenv("OPENAI_API_KEY") or cfg.OPENAI_API_KEY or "").strip()
    if configured:
        return configured
    return (get_setting(conn, KEY_SETTING, "", business_id=business_id) or "").strip()


def _require_ai(conn, user):
    engine = _engine()
    if engine is None:
        raise HTTPException(503, "AI is unavailable for this installation or database backend.")
    if not _enabled(conn):
        raise HTTPException(503, "AI is disabled. The platform administrator can enable it.")
    pipeline, cfg = engine
    key = _api_key(conn, cfg, biz_id(user))
    if not key:
        raise HTTPException(503, "No OpenAI API key is configured for this business.")
    return pipeline, cfg, key


def _allowed_tables(user):
    return CASHIER_TABLES if role_of(user) == "cashier" else None


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class KeyBody(BaseModel):
    key: str = Field(max_length=500)


class TtsBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("/status")
def ai_status(user=Depends(current_user), conn=Depends(get_db)):
    engine = _engine()
    if engine is None:
        return {"enabled": False, "model": None, "key_set": False,
                "reason": "AI requires the optional pos-ai package and SQLite."}
    _, cfg = engine
    enabled = _enabled(conn)
    key_set = bool(_api_key(conn, cfg, biz_id(user)))
    reason = None
    if not enabled:
        reason = "AI is disabled by the platform administrator."
    elif not key_set:
        reason = "No OpenAI API key is configured for this business."
    return {"enabled": enabled, "model": cfg.OPENAI_MODEL,
            "key_set": key_set, "reason": reason}


@router.post("/ask")
def ai_ask(body: AskBody, user=Depends(current_user), conn=Depends(get_db)):
    pipeline, cfg, key = _require_ai(conn, user)
    try:
        return pipeline.ask(
            body.question.strip(), business_id=biz_id(user),
            username=user["username"], db_path=str(app_db.DB_PATH), api_key=key,
            base_url=cfg.OPENAI_BASE_URL, model=cfg.OPENAI_MODEL,
            allowed_tables=_allowed_tables(user))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        logger.warning("AI configuration error for business %s: %s", biz_id(user), exc)
        raise HTTPException(503, "AI is not configured correctly.") from exc
    except Exception as exc:  # noqa: BLE001 - provider/network/parser failures
        logger.exception("AI request failed for business %s", biz_id(user))
        raise HTTPException(502, "The AI provider could not answer this request.") from exc


@router.post("/key")
def ai_set_key(body: KeyBody, user=Depends(owner_only), conn=Depends(get_db)):
    """Save this tenant's key without ever returning it in a settings response."""
    key = body.key.strip()
    if key and len(key) < 8:
        raise HTTPException(400, "Enter a valid API key, or leave it empty to remove it.")
    set_setting(conn, KEY_SETTING, key, business_id=biz_id(user))
    audit.log(conn, user["id"], "update", "settings", None,
              {"openai_api_key": "***"}, business_id=biz_id(user))
    return {"ok": True}


@router.get("/analytics")
def ai_analytics(user=Depends(owner_only), conn=Depends(get_db)):
    engine = _engine()
    if engine is None:
        raise HTTPException(503, "AI is unavailable for this installation.")
    from pos_ai import observability
    if role_of(user) == "superadmin":
        snap = observability.snapshot()
        tenants = observability.tenant_usage()
        names = {r["id"]: r["name"] for r in conn.execute(
            "SELECT id, name FROM businesses").fetchall()}
        snap["by_business"] = [
            {"business_id": bid, "business_name": names.get(bid, f"#{bid}"), **stats}
            for bid, stats in sorted(tenants.items())]
        return snap

    # Never expose global in-memory totals or another tenant's prompts/SQL.
    bid = biz_id(user)
    own = observability.tenant_usage().get(bid, {
        "requests": 0, "cache_hits": 0, "tokens_in": 0, "tokens_out": 0,
        "cost_usd": 0.0, "errors": 0})
    recent = [r for r in observability.snapshot()["recent"]
              if r.get("business_id") == bid]
    return {"totals": own, "recent": recent[-30:], "business_id": bid,
            "cache_hit_rate": (round(own["cache_hits"] / own["requests"], 3)
                               if own["requests"] else 0.0)}


@router.post("/transcribe")
async def ai_transcribe(file: UploadFile = File(...), language: str | None = None,
                        user=Depends(current_user), conn=Depends(get_db)):
    pipeline, cfg, key = _require_ai(conn, user)
    data = await file.read(cfg.MAX_AUDIO_BYTES + 1)
    if len(data) > cfg.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file too large.")
    if not data:
        raise HTTPException(400, "Empty audio file.")
    suffix = Path(file.filename or "audio.webm").suffix[:16].lower()
    if suffix not in {".webm", ".wav", ".mp3", ".mp4", ".m4a", ".mpeg", ".mpga", ".ogg", ".flac"}:
        raise HTTPException(400, "Unsupported audio format.")
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False, dir="/tmp/opencode")
    started = time.time()
    try:
        tmp.write(data)
        tmp.close()
        try:
            with open(tmp.name, "rb") as stream:
                kwargs = {"model": cfg.STT_MODEL, "file": stream}
                if language:
                    kwargs["language"] = language[:20]
                result = pipeline.get_client(key, cfg.OPENAI_BASE_URL).audio.transcriptions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.exception("AI transcription failed for business %s", biz_id(user))
            raise HTTPException(502, "Transcription failed; see server logs.") from exc
        latency = int((time.time() - started) * 1000)
        from pos_ai import observability
        observability.log_audio("stt", cfg.STT_MODEL, latency,
                                seconds=len(data) / 32000,
                                business_id=biz_id(user), username=user["username"])
        return {"text": (result.text or "").strip(), "latency_ms": latency}
    finally:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)


@router.post("/tts")
def ai_tts(body: TtsBody, user=Depends(current_user), conn=Depends(get_db)):
    pipeline, cfg, key = _require_ai(conn, user)
    text = body.text.strip()
    started = time.time()
    try:
        result = pipeline.get_client(key, cfg.OPENAI_BASE_URL).audio.speech.create(
            model=cfg.TTS_MODEL, voice=cfg.TTS_VOICE, input=text)
    except Exception as exc:  # noqa: BLE001
        logger.exception("AI speech generation failed for business %s", biz_id(user))
        raise HTTPException(502, "Speech generation failed; see server logs.") from exc
    from pos_ai import observability
    observability.log_audio("tts", cfg.TTS_MODEL,
                            int((time.time() - started) * 1000), chars=len(text),
                            business_id=biz_id(user), username=user["username"])
    return Response(content=result.content, media_type="audio/mpeg")

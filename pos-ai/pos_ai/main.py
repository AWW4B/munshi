"""Standalone FastAPI server; loopback-only unless bearer auth is configured."""
from __future__ import annotations

import hmac
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import config, observability, pipeline, schema_kb, tenant

app = FastAPI(title="POS AI Assistant", version="1.2.0")
UI_PATH = Path(__file__).resolve().parent / "ui" / "index.html"


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=config.MAX_QUESTION_CHARS)
    business_id: int


class TtsBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    business_id: int | None = None


@app.middleware("http")
async def standalone_auth(request: Request, call_next):
    """Protect every non-health API when POS_AI_API_KEY is explicitly set."""
    configured = config.API_KEY
    path = request.url.path
    if configured and path.startswith("/api/") and path != "/api/health":
        supplied = request.headers.get("Authorization", "")
        scheme, _, credential = supplied.partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(credential, configured):
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


@app.get("/")
def home():
    return FileResponse(UI_PATH)


@app.get("/api/health")
def health():
    path = config.resolve_db_path()
    return {
        "status": "ok", "db_exists": Path(path).exists(),
        "model": config.OPENAI_MODEL, "api_key_set": bool(config.OPENAI_API_KEY),
        "auth_required": bool(config.API_KEY),
    }


@app.get("/api/businesses")
def list_businesses():
    # Names/IDs are needed by the loopback selector; no rows or settings are read.
    conn = schema_kb.connect_ro()
    try:
        return {"businesses": schema_kb.businesses(conn)}
    finally:
        conn.close()


@app.get("/api/schema")
def schema_summary(business_id: int):
    conn = schema_kb.connect_ro()
    try:
        tenant.apply_tenant_views(conn, business_id)
        fingerprint = pipeline.database_fingerprint(conn, config.resolve_db_path()) + (business_id,)
        docs = pipeline._docs(conn, fingerprint)
        return {"tables": [d["table"] for d in docs if d["kind"] == "table"]}
    finally:
        conn.close()


@app.post("/api/ask")
def ask(body: AskBody):
    try:
        return pipeline.ask(body.question, body.business_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        print(f"AI request failed for tenant {body.business_id}: {exc}")
        raise HTTPException(502, "AI request failed; see server logs for details.") from exc


@app.get("/api/analytics")
def analytics():
    snap = observability.snapshot()
    snap["by_business"] = observability.tenant_usage()
    return snap


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...), language: str | None = None,
                     business_id: int | None = Form(None)):
    data = await file.read(config.MAX_AUDIO_BYTES + 1)
    if len(data) > config.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file too large.")
    if not data:
        raise HTTPException(400, "Empty audio file.")
    suffix = Path(file.filename or "audio.webm").suffix[:16] or ".webm"
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    t0 = time.time()
    try:
        tmp.write(data)
        tmp.close()
        try:
            with open(tmp.name, "rb") as f:
                kwargs = {"model": config.STT_MODEL, "file": f}
                if language:
                    kwargs["language"] = language
                res = pipeline.get_client().audio.transcriptions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            observability.log_audio(
                "stt", config.STT_MODEL, int((time.time() - t0) * 1000),
                seconds=len(data) / 32000, business_id=business_id, error=str(exc)[:200],
            )
            raise HTTPException(502, "Transcription failed; see server logs for details.") from exc
        latency_ms = int((time.time() - t0) * 1000)
        observability.log_audio(
            "stt", config.STT_MODEL, latency_ms,
            seconds=len(data) / 32000, business_id=business_id,
        )
        return {"text": (res.text or "").strip(), "latency_ms": latency_ms}
    finally:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)


@app.post("/api/tts")
def tts(body: TtsBody):
    text = body.text.strip()
    t0 = time.time()
    try:
        res = pipeline.get_client().audio.speech.create(
            model=config.TTS_MODEL, voice=config.TTS_VOICE, input=text)
        audio = res.content
    except Exception as exc:  # noqa: BLE001
        observability.log_audio(
            "tts", config.TTS_MODEL, int((time.time() - t0) * 1000),
            chars=len(text), business_id=body.business_id, error=str(exc)[:200],
        )
        raise HTTPException(502, "Speech generation failed; see server logs for details.") from exc
    observability.log_audio(
        "tts", config.TTS_MODEL, int((time.time() - t0) * 1000),
        chars=len(text), business_id=body.business_id,
    )
    return Response(content=audio, media_type="audio/mpeg")


if __name__ == "__main__":
    import uvicorn

    config.validate_server_security()
    print(f"POS AI assistant → http://{config.HOST}:{config.PORT}")
    uvicorn.run(app, host=config.HOST, port=config.PORT)

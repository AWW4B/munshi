"""Optional, tenant-isolated AI assistant integration.

The standalone engine is available only for SQLite. Every request supplies its
own database path and credentials; no tenant key or DB path is written into
process-global AI configuration. Physical TEMP views and the SQL authorizer in
pos-ai provide isolation independently of the LLM prompt.
"""
import json
import logging
import math
import threading
import os
import sys
import tempfile
from collections import OrderedDict
import time
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import audit, db as app_db
from .. import agent_access, agent_chat, agent_help, agent_memory, agent_tools, cloud, roman, speech_local, summary_local
from ..db import BACKEND, get_db, get_setting, set_setting, shop_now
from ..security import role_of
from .deps import biz_id, current_user, owner_only

POS_AI_DIR = Path(__file__).resolve().parents[3] / "pos-ai"
if POS_AI_DIR.is_dir() and str(POS_AI_DIR) not in sys.path:
    sys.path.insert(0, str(POS_AI_DIR))

KEY_SETTING = "openai_api_key"
STT_CONTEXT = ("A shopkeeper in Pakistan speaking Urdu, sometimes English, to a point-of-sale assistant: "
               "sales, stock, expenses, customers and udhaar.")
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


LOCAL_STATES = {
    "offline": "The internet or the online service is not reachable.",
    "not_requested": "Access has not been requested yet. The shop Owner can request it in the assistant on the shop computer.",
    "pending": "Access was requested and is waiting for approval.",
    "denied": "Access was not approved. The Owner can request it again.",
    "revoked": "Access was withdrawn. The Owner can request it again.",
    "blocked": "The business owner has switched the assistant off for this shop.",
    "not_granted": "You have not been given the assistant. Ask your manager or the shop owner.",
}


def _model_name() -> str:
    engine = _engine()
    return engine[1].OPENAI_MODEL if engine else ""


def _local() -> bool:
    return bool(os.getenv("POS_LOCAL"))


def _local_state(conn, user) -> str:
    result = cloud.access(conn, biz_id(user))
    if result["online"] is False:
        return "offline"
    if result["state"] != "not_requested":
        cloud.remember_state(conn, biz_id(user), result["state"])
    return result["state"]


def _refuse(conn, user, code: int, why: str):
    """A refusal in the person's own language."""
    raise HTTPException(code, why if agent_tools.reply_style(conn, user) == "en" else roman.tr(why))


def _may_use(conn, user) -> None:
    """Every use of the assistant on a shop computer: the business is approved and this
    person has been let in. Works offline from the last answer."""
    if not _local():
        return
    state = cloud.known_state(conn, biz_id(user))
    if state != "approved":
        _refuse(conn, user, 403, LOCAL_STATES.get(state, "The assistant is not available."))
    if not agent_access.allowed(conn, user):
        _refuse(conn, user, 403, LOCAL_STATES["not_granted"])


def _require_ai(conn, user):
    """Returns (pipeline, config, api key, base URL)."""
    engine = _engine()
    if engine is None:
        raise HTTPException(503, "AI is unavailable for this installation or database backend.")
    if _local():
        # The shop holds no model key: calls go through the online proxy, which
        # checks this shop's approval on every one.
        state = cloud.known_state(conn, biz_id(user))  # no network wait on the way to an answer
        if state != "approved":
            raise HTTPException(503, f"I cannot answer questions yet. {LOCAL_STATES.get(state, '')}".strip())
        return (*engine, cloud.token(conn, biz_id(user)), cloud.proxy_url())
    if not _enabled(conn):
        raise HTTPException(503, "AI is disabled. The platform administrator can enable it.")
    pipeline, cfg = engine
    key = _api_key(conn, cfg, biz_id(user))
    if not key:
        raise HTTPException(503, "No OpenAI API key is configured for this business.")
    return pipeline, cfg, key, cfg.OPENAI_BASE_URL


def _allowed_tables(user):
    return CASHIER_TABLES if role_of(user) == "cashier" else None


# What a person may pick; the paid ones run online and are billed to the business.
LISTEN_CHOICES = {"free": None, "good": "gpt-4o-mini-transcribe", "best": None}
SPEAK_CHOICES = {"good": "gpt-4o-mini-tts", "best": None, "off": None}


def voice_choice(conn, user) -> dict:
    saved = (get_setting(conn, f"tenant:{biz_id(user)}:voice:{user['id']}", "") or "best,best").split(",")
    listen, speak = (saved + ["best"])[:2]
    return {"listen": listen if listen in LISTEN_CHOICES else "best",
            "speak": speak if speak in SPEAK_CHOICES else "best"}


@router.get("/voice")
def voice(user=Depends(current_user), conn=Depends(get_db)):
    return {**voice_choice(conn, user), "free": speech_local.status(), "reply": agent_tools.reply_style(conn, user)}


class VoiceBody(BaseModel):
    listen: str
    speak: str
    reply: str | None = None


@router.post("/voice")
def set_voice(body: VoiceBody, user=Depends(current_user), conn=Depends(get_db)):
    if body.listen not in LISTEN_CHOICES or body.speak not in SPEAK_CHOICES:
        raise HTTPException(400, "Unknown voice choice.")
    set_setting(conn, f"tenant:{biz_id(user)}:voice:{user['id']}", f"{body.listen},{body.speak}")
    if body.reply is not None:
        if body.reply not in ("roman_ur", "en"):
            raise HTTPException(400, "Choose Roman Urdu or English.")
        set_setting(conn, f"tenant:{biz_id(user)}:reply:{user['id']}", body.reply)
    conn.commit()
    return voice(user, conn)


@router.post("/voice/install")
def install_voice(user=Depends(current_user), conn=Depends(get_db)):
    if role_of(user) == "cashier":
        raise HTTPException(403, "Ask the owner or a manager to download free listening.")
    try:
        speech_local.install()
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return voice(user, conn)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    screen: bool = False
    page: dict | None = None  # what the app shows; used on this computer only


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
    if _local():
        state = _local_state(conn, user)
        if state in ("approved", "offline") and not agent_access.allowed(conn, user):
            state = "not_granted"
        ready = state == "approved"
        choice = voice_choice(conn, user)
        # free listening runs here, so it also works while the online service cannot be reached
        allowed = ready or (state == "offline" and cloud.known_state(conn, biz_id(user)) == "approved"
                            and agent_access.allowed(conn, user))
        listens = allowed and speech_local.installed() if choice["listen"] == "free" else ready
        return {"enabled": ready, "model": cfg.OPENAI_MODEL, "key_set": ready,
                "access": state, "reply": agent_tools.reply_style(conn, user), "reason": None if ready else (LOCAL_STATES[state] if agent_tools.reply_style(conn, user) == "en" else roman.tr(LOCAL_STATES[state])), **choice,
                "can_listen": listens, "can_speak": ready and choice["speak"] != "off"}
    if not enabled:
        reason = "AI is disabled by the platform administrator."
    elif not key_set:
        reason = "No OpenAI API key is configured for this business."
    return {"enabled": enabled, "model": cfg.OPENAI_MODEL,
            "key_set": key_set, "reason": reason}


@router.post("/access/request")
def ai_request_access(user=Depends(owner_only), conn=Depends(get_db)):
    """Ask the platform for assistant access (registers this computer the first time)."""
    if not _local():
        raise HTTPException(400, "Access requests are made from a shop computer.")
    try:
        result = cloud.request_access(conn, biz_id(user))
    except cloud.Offline:
        raise HTTPException(503, LOCAL_STATES["offline"])
    except cloud.Refused as exc:
        raise HTTPException(502, str(exc))
    audit.log(conn, user["id"], "update", "settings", None, {"assistant_access": "requested"},
              business_id=biz_id(user))
    return result


def _record(tool: str) -> None:
    """Activity metadata for the platform: the kind of tool only, never its words."""
    if _local():
        kind = {"help": "help", "open_screen": "open_screen", "query": "query"}.get(tool, "action")
        cloud.record(f"agent.{kind}", True)


class ConfirmBody(BaseModel):
    action_id: str = Field(min_length=1, max_length=40)
    accept: bool
    screen: bool = False  # the desktop app does it on the real screens


class OperatedBody(BaseModel):
    ok: bool


@router.post("/operated")
def ai_operated(body: OperatedBody, user=Depends(current_user)):
    """The app reports how an on-screen action ended (metadata only)."""
    if _local():
        cloud.record("agent.action", body.ok)
    return {"ok": True}


def _worded(result: dict, conn, user) -> dict:
    style = agent_tools.reply_style(conn, user)
    return {**roman.reply(result, style), "style": style}


@router.post("/confirm")
def ai_confirm(body: ConfirmBody, user=Depends(current_user), conn=Depends(get_db)):
    """Carry out (or drop) the action the assistant proposed to this user."""
    _may_use(conn, user)
    result = agent_tools.decide(body.action_id, body.accept, user, conn, body.screen)
    _record(result["tool"])
    worded = _worded(result, conn, user)
    if worded.get("tool") != "operate":  # an action on screen is noted when it ends, with what the screen said
        _keep(conn, user, "ai", worded.get("answer"), worded.get("tool") or "")
    return worded


# ---- the one chat: kept on this computer, summarised in the background, told to the model in small part
_folding: set = set()


def _summary_engine(conn, business: int) -> str:
    return get_setting(conn, f"tenant:{business}:summary_engine", "online")


def _write_summary(user: dict, engine: str, conn):
    def write(old, messages):
        if engine == "local":
            try:
                return summary_local.summarize(old, messages, agent_chat.SUMMARY_CHARS)
            except Exception as exc:  # noqa: BLE001 - the online model, then the free rules, take over
                logger.info("Local summary not used: %s", type(exc).__name__)
        if engine in ("online", "local"):
            try:
                pipeline, cfg, key, base_url = _require_ai(conn, user)
                lines = "\n".join(f"{'Shopkeeper' if m['role'] == 'user' else 'Assistant'}: {' '.join(m['text'].split())[:300]}"
                                  for m in messages)[-6000:]
                out = pipeline.llm(
                    [{"role": "system", "content": "You keep notes for a shop assistant. Merge the earlier notes and the new "
                      f"conversation into short notes (under {agent_chat.SUMMARY_CHARS // 6} words): what the shopkeeper asked about, "
                      "what was done, and any names, products or figures a follow-up may need. Reply JSON {\"summary\": text}."},
                     {"role": "user", "content": f"Earlier notes:\n{old or '(none)'}\n\nNew conversation:\n{lines}"}],
                    json_mode=True, stage="summary", api_key=key, base_url=base_url, model=cfg.OPENAI_MODEL,
                    business_id=biz_id(user), username=user["username"])
                return str(json.loads(out).get("summary") or "")
            except Exception as exc:  # noqa: BLE001
                logger.info("Online summary not used: %s", type(exc).__name__)
        return agent_chat.rules_summary(old, messages)
    return write


def _summarize_later(user: dict, engine: str) -> None:
    """Never while the person waits: a short thread of its own, one at a time for each person."""
    key = (biz_id(user), user["id"])
    if key in _folding:
        return
    _folding.add(key)

    def work():
        conn = app_db.connect()
        try:
            agent_chat.fold(conn, key[0], key[1], _write_summary(user, engine, conn))
        except Exception:  # noqa: BLE001 - the next message tries again
            logger.exception("Chat summary failed")
        finally:
            conn.close()
            _folding.discard(key)
    threading.Thread(target=work, daemon=True).start()


def _keep(conn, user, role: str, text, tool: str = "") -> None:
    due = agent_chat.add(conn, biz_id(user), user["id"], role, text, tool)
    if due:
        _summarize_later(dict(user), _summary_engine(conn, biz_id(user)))


@router.get("/chat")
def ai_chat(before: int = 0, limit: int = 40, user=Depends(current_user), conn=Depends(get_db)):
    """This person's one conversation, newest last. ``before`` pages back into older messages."""
    return agent_chat.history(conn, biz_id(user), user["id"], before, limit)


class NoteBody(BaseModel):
    role: str = Field(pattern="^(ai|err)$")
    text: str = Field(max_length=agent_chat.TEXT_CHARS)
    done: bool = False


@router.post("/chat/note")
def ai_chat_note(body: NoteBody, user=Depends(current_user), conn=Depends(get_db)):
    """How an action on screen ended, as the screen told the person."""
    _keep(conn, user, body.role, body.text, "confirmed" if body.done else "")
    return {"ok": True}


@router.get("/memory")
def ai_memory(user=Depends(current_user), conn=Depends(get_db)):
    return {"engine": _summary_engine(conn, biz_id(user)), "local": summary_local.status()}


class MemoryBody(BaseModel):
    engine: str = Field(pattern="^(online|local|rules)$")


@router.post("/memory")
def ai_set_memory(body: MemoryBody, user=Depends(owner_only), conn=Depends(get_db)):
    set_setting(conn, f"tenant:{biz_id(user)}:summary_engine", body.engine, business_id=biz_id(user))
    return {"engine": body.engine, "local": summary_local.status()}


@router.post("/memory/install")
def ai_install_memory(user=Depends(owner_only), conn=Depends(get_db)):
    summary_local.install()
    return {"engine": _summary_engine(conn, biz_id(user)), "local": summary_local.status()}


@router.post("/ask")
def ai_ask(body: AskBody, user=Depends(current_user), conn=Depends(get_db)):
    _may_use(conn, user)
    context = agent_chat.context(conn, biz_id(user), user["id"])  # before this message joins it
    _keep(conn, user, "user", body.question)
    result = _ask(body, user, conn, context)
    _keep(conn, user, "ai", result.get("answer"), result.get("tool") or "")
    return result


def _ask(body, user, conn, context=""):
    _may_use(conn, user)
    # Common commands need no model, so they also work offline.
    handled = agent_tools.handle(body.question, user, conn, body.screen, body.page)
    if handled:
        _record(handled["tool"])
        return _worded(handled, conn, user)
    role = role_of(user)
    unavailable = lambda why: _worded({**agent_help.fallback(body.question, role, why), "tool": "help"}, conn, user)
    business, style = biz_id(user), agent_tools.reply_style(conn, user)
    question = agent_memory.with_context(conn, business, user["id"], body.question.strip())
    model = _model_name()
    key_of = agent_memory.plan_key(question, role, model, style, agent_tools.currency(conn, business))
    today = shop_now()[:10]

    def answer(pipeline, plan=None, key=None, base_url=None):
        result = pipeline.ask(
            question, business_id=business, username=user["username"], db_path=str(app_db.DB_PATH),
            api_key=key, base_url=base_url, model=model, allowed_tables=_allowed_tables(user),
            currency=agent_tools.currency(conn, business), answer_lang=style, plan=plan, context=context)
        learned = result.pop("plan", None)
        if result.get("sql"):
            if learned and not plan:
                agent_memory.learn(conn, business, key_of, learned, today)
            agent_memory.remember_turn(conn, business, user["id"], question, "query")
            _record("query")
        return {**result, "tool": "query", "style": style}

    # Asked before: run the same query on today's figures. No model, no cost, and it works offline.
    plan, engine = agent_memory.recall(conn, business, key_of, today), _engine()
    if plan and engine:
        try:
            return answer(engine[0], plan=plan)
        except Exception:  # noqa: BLE001 - the records changed shape: ask the model afresh
            agent_memory.forget(conn, business, key_of)
    try:
        pipeline, cfg, key, base_url = _require_ai(conn, user)
    except HTTPException as exc:
        return unavailable(str(exc.detail))

    def llm(messages):
        return pipeline.llm(messages, json_mode=True, stage="intent", api_key=key, base_url=base_url,
                            model=cfg.OPENAI_MODEL, business_id=biz_id(user), username=user["username"])
    # First the model only chooses: an action, a page of the app map, or a data question. A plain
    # question about figures needs no choosing, which saves that call and its wait.
    try:
        chosen = None if question != body.question.strip() or agent_tools.asks_for_figures(question) \
            else agent_tools.model_command(body.question, llm, user, conn, context)
    except Exception as exc:  # noqa: BLE001 - provider/network failures
        logger.warning("Intent request failed: %s", type(exc).__name__)
        return unavailable("The online assistant could not be reached just now.")
    if chosen:
        _record(chosen["tool"])
        return _worded(chosen, conn, user)
    try:
        result = answer(pipeline, key=key, base_url=base_url)
        if not result.get("sql"):
            return unavailable("Your shop's records cannot answer that.")
        return result
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        logger.warning("AI configuration error for business %s: %s", biz_id(user), exc)
        raise HTTPException(503, "AI is not configured correctly.") from exc
    except Exception:  # noqa: BLE001 - provider/network/parser failures
        logger.exception("AI request failed for business %s", biz_id(user))
        return unavailable("I could not work that out from your records.")


@router.post("/key")
def ai_set_key(body: KeyBody, user=Depends(owner_only), conn=Depends(get_db)):
    """Save this tenant's key without ever returning it in a settings response."""
    key = body.key.strip()
    if key and _local():
        raise HTTPException(400, "The assistant uses the online service. No key is stored on this computer.")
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
    _may_use(conn, user)
    choice = voice_choice(conn, user)["listen"] if _local() else "best"
    if choice == "free":
        data = await file.read(10_000_000 + 1)
        if len(data) > 10_000_000:
            raise HTTPException(413, "Audio file too large.")
        started = time.time()
        try:
            text = await run_in_threadpool(speech_local.transcribe, data)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return {"text": text, "latency_ms": int((time.time() - started) * 1000), "confidence": None}
    pipeline, cfg, key, base_url = _require_ai(conn, user)
    model = LISTEN_CHOICES[choice] or cfg.STT_MODEL
    data = await file.read(cfg.MAX_AUDIO_BYTES + 1)
    if len(data) > cfg.MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio file too large.")
    if not data:
        raise HTTPException(400, "Empty audio file.")
    suffix = Path(file.filename or "audio.webm").suffix[:16].lower()
    if suffix not in {".webm", ".wav", ".mp3", ".mp4", ".m4a", ".mpeg", ".mpga", ".ogg", ".flac"}:
        raise HTTPException(400, "Unsupported audio format.")
    tmp = tempfile.NamedTemporaryFile(suffix=suffix, delete=False)
    started = time.time()
    try:
        tmp.write(data)
        tmp.close()
        try:
            with open(tmp.name, "rb") as stream:
                # Urdu is expected, with English words mixed in or whole sentences in English
                kwargs = {"model": model, "file": stream, "response_format": "json",
                          "prompt": STT_CONTEXT,
                          "extra_body": {"languages": [language[:2]] if language else ["ur", "en"]}}
                result = pipeline.get_client(key, base_url).audio.transcriptions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.exception("AI transcription failed for business %s", biz_id(user))
            raise HTTPException(502, "Transcription failed; see server logs.") from exc
        latency = int((time.time() - started) * 1000)
        from pos_ai import observability
        observability.log_audio("stt", model, latency,
                                seconds=len(data) / 32000,
                                business_id=biz_id(user), username=user["username"])
        scores = [p.logprob for p in (getattr(result, "logprobs", None) or [])]
        confidence = round(math.exp(sum(scores) / len(scores)), 3) if scores else None
        return {"text": (result.text or "").strip(), "latency_ms": latency, "confidence": confidence}
    finally:
        tmp.close()
        Path(tmp.name).unlink(missing_ok=True)


# speech already made, in memory only; small enough for a 2 GB computer
_spoken: OrderedDict = OrderedDict()
SPOKEN_BYTES = 6_000_000


@router.post("/tts")
def ai_tts(body: TtsBody, user=Depends(current_user), conn=Depends(get_db)):
    _may_use(conn, user)
    choice = voice_choice(conn, user)["speak"] if _local() else "best"
    if choice == "off":
        raise HTTPException(400, "Speaking is switched off in Voice.")
    pipeline, cfg, key, base_url = _require_ai(conn, user)
    model = SPEAK_CHOICES[choice] or cfg.TTS_MODEL
    text = body.text.strip()
    said = (model, cfg.TTS_VOICE, text)
    if said in _spoken:  # greetings, guides and confirmations repeat: no wait and no cost
        _spoken.move_to_end(said)
        return Response(_spoken[said][0], media_type=_spoken[said][1])
    started = time.time()
    try:
        result = pipeline.get_client(key, base_url).audio.speech.create(
            model=model, voice=cfg.TTS_VOICE, input=text)
    except Exception as exc:  # noqa: BLE001
        logger.exception("AI speech generation failed for business %s", biz_id(user))
        raise HTTPException(502, "Speech generation failed; see server logs.") from exc
    from pos_ai import observability
    observability.log_audio("tts", model,
                            int((time.time() - started) * 1000), chars=len(text),
                            business_id=biz_id(user), username=user["username"])
    kind = "audio/wav" if result.content[:4] == b"RIFF" else "audio/mpeg"
    _spoken[said] = (result.content, kind)
    while sum(len(sound) for sound, _ in _spoken.values()) > SPOKEN_BYTES:
        _spoken.popitem(last=False)
    return Response(content=result.content, media_type=kind)

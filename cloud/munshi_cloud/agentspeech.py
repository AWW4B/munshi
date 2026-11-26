"""The shop computer's voice through the Munshi cloud: it holds no speech key, so the server hears and speaks for it.

    POST /api/agent/transcribe   one recording in (multipart `audio`, optional `language`, `keyterms`), the text out
    POST /api/agent/speak        one sentence read aloud, streamed back as the voice service produces it

Both need the shop's enrolled agent token (the same check as the AI proxy), are rate limited per computer, and keep
nothing: the recording is held in memory for the length of the request, and the sentence is never stored. The only
thing recorded is a numbers-only activity line (language, size, time to first byte), so the portal can show how fast
the voice is.
"""

from __future__ import annotations

import json
import logging
import time

from aiohttp import web

from . import entitlements
from .agentproxy import _authenticate, _usage_store
from .api import AICONFIG, LIMITER, SPEECH, STORE, _error, _json_body, _looks_like_audio

log = logging.getLogger("munshi.agentspeech")

MAX_AUDIO_BYTES = 10 * 1024 * 1024
SPEAKS_PER_MINUTE = 120        # one reply is read a sentence at a time
TRANSCRIBES_PER_MINUTE = 30


def _note(app: web.Application, agent: dict, event: str, message: str) -> None:
    """A numbers-only line in the agent activity log: never the words."""
    try:
        with _usage_store(app)._tx() as c:
            c.execute("INSERT INTO agent_events (created_at, agent_id, tenant_id, shop_id, severity, event, message, version) "
                      "VALUES (?,?,?,?,?,?,?,?)", (time.time(), agent["id"], agent["tenant_id"], agent["shop_id"], "info", event, message[:500], ""))
    except Exception:  # noqa: BLE001 - accounting must never break a voice
        log.warning("could not record a voice call", exc_info=True)


async def speak(request: web.Request) -> web.StreamResponse:
    """Text to speech for the shop computer: the sentence only (no rows), never stored. The audio is sent on as it is produced."""
    from .speech import SpeechError, SpeechNotConfigured

    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not entitlements.resolve(request.app[STORE], agent["tenant_id"], agent["shop_id"])["features"].get("voice"):
        return entitlements.deny_response("voice")      # the server's voice is part of the paid assistant
    if not await request.app[LIMITER].allow(f"agent-tts:{agent['id']}", SPEAKS_PER_MINUTE, 60):
        return _error(429, "Too many requests. Wait a minute.")
    body = await _json_body(request)
    text, language = str(body.get("text", "")).strip(), body.get("language")
    if not text or len(text) > 2000 or language not in request.app[AICONFIG].languages:
        return _error(400, "Send text (up to 2000 characters) and a language (ur, en, pa or ps).")
    started = time.perf_counter()
    try:
        stream = await request.app[SPEECH].open_stream(text, language)
    except SpeechNotConfigured:
        return _error(501, "Text to speech is not configured on the Munshi server.")
    except SpeechError:
        return _error(502, "The voice service could not read that.")
    resp = web.StreamResponse(headers={"Content-Type": stream.content_type, "Cache-Control": "no-store",
                                       "X-Munshi-Tts-First-Byte-Ms": str(stream.first_byte_ms)})
    await resp.prepare(request)
    sent = 0
    try:
        async for chunk in stream.chunks():
            await resp.write(chunk)
            sent += len(chunk)
        await resp.write_eof()
    except (ConnectionResetError, ConnectionError):
        pass        # the shop computer stopped listening (the owner interrupted the voice)
    finally:
        await stream.close()
    _note(request.app, agent, "tts", f"lang={language} chars={len(text)} first_byte_ms={stream.first_byte_ms} "
                                     f"total_ms={int((time.perf_counter() - started) * 1000)} bytes={sent} provider={stream.provider}")
    return resp


async def transcribe(request: web.Request) -> web.Response:
    """Speech to text for the shop computer: multipart `audio` (up to 10 MB), optional `language` and `keyterms` (JSON list)."""
    from .speech import SpeechError, SpeechNotConfigured

    agent = await _authenticate(request)
    if isinstance(agent, web.Response):
        return agent
    if not entitlements.resolve(request.app[STORE], agent["tenant_id"], agent["shop_id"])["features"].get("voice"):
        return entitlements.deny_response("voice")      # the server's voice is part of the paid assistant
    app = request.app
    if not await app[LIMITER].allow(f"agent-stt:{agent['id']}", TRANSCRIBES_PER_MINUTE, 60):
        return _error(429, "Too many recordings. Wait a minute.")
    if not app[SPEECH].can_transcribe:
        return _error(501, "Speech to text is not configured on the Munshi server.")
    audio, audio_type, language, keyterms = None, "", None, []
    try:
        async for part in await request.multipart():
            if part.name == "audio":
                audio_type = part.headers.get("Content-Type", "")
                data = bytearray()
                while chunk := await part.read_chunk(64 * 1024):
                    data += chunk
                    if len(data) > MAX_AUDIO_BYTES:
                        return _error(413, "The recording is too long.")
                audio = bytes(data)
            elif part.name == "language":
                language = (await part.text())[:8].strip().lower() or None
            elif part.name == "keyterms":
                try:
                    raw = json.loads((await part.text())[:4000])
                except ValueError:
                    raw = []
                keyterms = [str(t)[:50] for t in raw[:40]] if isinstance(raw, list) else []
    except (ValueError, AssertionError):
        return _error(400, "Send the recording as multipart form data.")
    if not audio or not _looks_like_audio(audio):
        return _error(415, "That does not look like an audio recording.")
    if language not in app[AICONFIG].languages:
        language = None
    started = time.perf_counter()
    try:
        heard = await app[SPEECH].transcribe(audio, audio_type or "audio/webm", language=language, keyterms=keyterms)
    except SpeechNotConfigured:
        return _error(501, "Speech to text is not configured on the Munshi server.")
    except SpeechError:
        return _error(502, "The speech service could not hear that.")
    _note(app, agent, "stt", f"lang={heard.language or '-'} bytes={len(audio)} ms={int((time.perf_counter() - started) * 1000)} "
                             f"confidence={heard.confidence if heard.confidence is not None else '-'} provider={heard.provider}")
    return web.json_response({"text": heard.text, "confidence": heard.confidence, "language": heard.language,
                              "duration_s": heard.duration_s, "model": heard.model}, headers={"Cache-Control": "no-store"})


def add_agent_speech_routes(app: web.Application) -> None:
    app.router.add_post("/api/agent/speak", speak)
    app.router.add_post("/api/agent/transcribe", transcribe)

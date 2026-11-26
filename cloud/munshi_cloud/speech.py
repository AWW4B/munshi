"""Speech to text and text to speech behind one interface. The provider is chosen per direction and per language.

Verified against official documentation on 13 Nov 2026 (docs/blueprint/02_ARCHITECTURE_AND_DECISIONS.md, ADR-10):

  xAI    STT  POST https://api.x.ai/v1/stt   multipart, `file` must be the LAST field. Model grok-voice-transcribe-2.0
              (the default). Urdu is listed; Punjabi and Pashto are not. Per-word `confidence` in the response.
  xAI    TTS  POST https://api.x.ai/v1/tts   JSON {text, language (BCP-47 or "auto"), voice_id, output_format, speed}.
              No model id. Urdu, Punjabi and Pashto are not in the documented language list, so they are sent as "auto".
  Azure  STT  short-audio REST, WAV or OGG/Opus only. ps-AF and pa-IN are supported; ur-PK is not (ur-IN only).
  Azure  TTS  SSML REST. Voices: ur-PK-UzmaNeural/AsadNeural, ps-AF-LatifaNeural/GulNawazNeural, pa-IN-OjasNeural/VaaniNeural.
  Groq        STT `whisper-large-v3-turbo` via the OpenAI-compatible audio transcriptions endpoint.
  OpenAI      STT `gpt-transcribe` (the other transcribe models and whisper-1 shut down 26 Feb 2027); TTS models shut down
              6 Jan 2027, so the OpenAI TTS adapter is kept only as a legacy option.

Which provider handles which language is configuration (aiconfig.AIConfig.stt_for / tts_for), not code.
"browser" means the server does no speech work and the app uses the browser's Web Speech API.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import os
import time
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

import aiohttp

from .aiconfig import SPEECH_PRICES, AIConfig, SpeechConfig
from .llm import CallRecord, Trace
from .logsafe import scrub_secrets

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_TTS_CHARS = 2_000

# Azure text-to-speech. Pakistani Punjabi is written in Shahmukhi (Perso-Arabic), which the pa-IN voices (Gurmukhi) do not
# read, so Punjabi text is sent to the Urdu voice. This is an assumption to confirm by listening (docs/blueprint 05 s2.5).
_AZURE_TTS_LOCALE = {"ur": "ur-PK", "en": "en-IN", "pa": "ur-PK", "ps": "ps-AF"}
_AZURE_TTS_VOICE = {"ur": "ur-PK-UzmaNeural", "en": "en-IN-NeerjaNeural", "pa": "ur-PK-UzmaNeural", "ps": "ps-AF-LatifaNeural"}
_AZURE_STT_LOCALE = {"en": "en-IN", "pa": "pa-IN", "ps": "ps-AF", "ur": "ur-IN"}
_AZURE_STT_TYPES = {"audio/ogg": "audio/ogg; codecs=opus", "audio/wav": "audio/wav; codecs=audio/pcm; samplerate=16000", "audio/x-wav": "audio/wav; codecs=audio/pcm; samplerate=16000"}
_XAI_STT_LANGUAGES = {"en", "ur"}   # others are sent without a language hint so the model detects it

_CONTENT_TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav", "pcm": "audio/pcm", "opus": "audio/ogg", "aac": "audio/aac", "flac": "audio/flac"}
_LANGUAGE_NAMES = {"ur": "Urdu", "en": "English", "pa": "Punjabi", "ps": "Pashto"}


class SpeechError(Exception):
    pass


class SpeechNotConfigured(SpeechError):
    pass


@dataclass
class Transcript:
    text: str
    language: str = ""
    confidence: float | None = None     # mean of the provider's word confidences; None when it gives none
    duration_s: float = 0.0
    provider: str = ""
    model: str = ""
    elapsed_ms: int = 0
    words: list[dict] = field(default_factory=list)


@dataclass
class Speech:
    audio: bytes
    content_type: str
    characters: int
    provider: str
    elapsed_ms: int = 0


class SpeechStream:
    """One spoken answer arriving in pieces. The first piece is already in hand when this is returned, so the caller can send
    its headers knowing the provider answered; `first_byte_ms` is the time from asking to that first piece."""

    def __init__(self, content_type: str, first: bytes, rest, stack, provider: str, characters: int, first_byte_ms: int):
        self.content_type, self.provider, self.characters, self.first_byte_ms = content_type, provider, characters, first_byte_ms
        self._first, self._rest, self._stack = first, rest, stack

    async def chunks(self):
        try:
            yield self._first
            if self._rest is not None:
                async for chunk in self._rest:
                    if chunk:
                        yield chunk
        finally:
            await self.close()

    async def close(self) -> None:
        stack, self._stack = self._stack, None
        if stack is not None:
            await stack.aclose()


class SpeechService:
    def __init__(self, config: AIConfig, session_factory=None):
        self.config = config
        self._session_factory = session_factory or aiohttp.ClientSession

    # ---------- What is available ----------
    @property
    def can_transcribe(self) -> bool:
        return any(self.config.stt_for(lang).configured for lang in (None, "ps", "pa"))

    def tts_languages(self) -> list[str]:
        return [lang for lang in self.config.languages if self.config.tts_for(lang).configured]

    @property
    def can_speak(self) -> bool:
        return bool(self.tts_languages())

    def capabilities(self) -> dict:
        return {
            "stt": {"provider": self.config.stt.provider, "available": self.can_transcribe},
            "tts": {"provider": self.config.tts.provider, "available": self.can_speak, "languages": self.tts_languages()},
        }

    # ---------- Speech to text ----------
    async def transcribe(self, audio: bytes, content_type: str, language: str | None = None, keyterms: list[str] | None = None,
                         trace: Trace | None = None) -> Transcript:
        content_base = content_type.split(";")[0].strip().lower()
        cfg = self.config.stt_for(language)
        if cfg.provider == "azure" and content_base not in _AZURE_STT_TYPES:
            cfg = self.config.stt  # Azure's short-audio API cannot read webm/mp4: keep the default provider for this clip
        if not cfg.configured:
            raise SpeechNotConfigured("Speech to text is not configured on the server.")
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError("The recording is empty or too long.")
        started = time.perf_counter()
        handler = {"xai": self._stt_xai, "groq": self._stt_groq, "openai": self._stt_openai, "azure": self._stt_azure,
                   "munshi-cloud": self._stt_munshi_cloud}.get(cfg.provider)
        if handler is None:
            raise SpeechNotConfigured(f"Unknown speech-to-text provider {cfg.provider!r}.")
        try:
            result = await handler(cfg, audio, content_base, language or cfg.language, keyterms or [])
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._record(trace, "stt", cfg, started, "error", error=str(exc))
            raise SpeechError("The speech service did not respond.") from exc
        except SpeechError as exc:
            self._record(trace, "stt", cfg, started, "error", error=str(exc))
            raise
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        result.provider = cfg.provider
        self._record(trace, "stt", cfg, started, "ok", units=result.duration_s)
        return result

    async def _stt_xai(self, cfg: SpeechConfig, audio, content_type, language, keyterms) -> Transcript:
        model = cfg.model or "grok-voice-transcribe-2.0"
        form = aiohttp.FormData()
        form.add_field("model", model)
        if language in _XAI_STT_LANGUAGES:
            form.add_field("language", language)
        for term in keyterms[:100]:
            form.add_field("keyterm", term[:50])
        form.add_field("file", audio, filename="speech" + _extension(content_type), content_type=content_type)  # must be the last field
        data = await self._post("https://api.x.ai/v1/stt", cfg, data=form)
        words = data.get("words") or []
        scores = [w["confidence"] for w in words if isinstance(w.get("confidence"), (int, float))]
        return Transcript(text=(data.get("text") or "").strip(), language=(data.get("language") or "").split("-")[0],
                          confidence=round(sum(scores) / len(scores), 3) if scores else None,
                          duration_s=float(data.get("duration") or 0), model=model, words=words)

    async def _stt_openai(self, cfg: SpeechConfig, audio, content_type, language, keyterms) -> Transcript:
        model = cfg.model or "gpt-4o-transcribe"
        newer = model == "gpt-transcribe"
        form = aiohttp.FormData()
        form.add_field("model", model)
        if language:
            # gpt-transcribe takes `languages` (plural) and must not be sent the singular field; the 4o models take `language`.
            form.add_field("languages" if newer else "language", language)
        if not newer:
            form.add_field("response_format", "json")
            form.add_field("include[]", "logprobs")       # how sure the model was (gpt-4o-transcribe and gpt-4o-mini-transcribe)
        if model != "gpt-transcribe-diarize":
            form.add_field("prompt", _stt_prompt(keyterms))
        form.add_field("file", audio, filename="speech" + _extension(content_type), content_type=content_type)
        data = await self._post("https://api.openai.com/v1/audio/transcriptions", cfg, data=form)
        languages = data.get("languages")
        detected = (languages[0] if isinstance(languages, list) and languages else data.get("language", "")) or ""
        return Transcript(text=(data.get("text") or "").strip(), language=_iso(str(detected)) or (language or ""),
                          confidence=_logprob_confidence(data.get("logprobs")), duration_s=float(data.get("duration") or 0), model=model)

    async def _stt_munshi_cloud(self, cfg: SpeechConfig, audio, content_type, language, keyterms) -> Transcript:
        """A shop computer has no speech key: the Munshi cloud transcribes the recording (agentspeech.transcribe) and keeps nothing."""
        base, agent_id = _cloud_link()
        form = aiohttp.FormData()
        if language:
            form.add_field("language", language)
        if keyterms:
            form.add_field("keyterms", json.dumps(keyterms[:40]))
        form.add_field("audio", audio, filename="speech" + _extension(content_type), content_type=content_type)
        async with self._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)) as session:
            async with session.post(base + "/api/agent/transcribe", data=form,
                                    headers={"Authorization": f"Bearer {cfg.api_key}", "X-Munshi-Agent": agent_id}) as resp:
                if resp.status == 501:
                    raise SpeechNotConfigured("The Munshi server has no speech to text set up.")
                if resp.status >= 400:
                    raise SpeechError(f"Munshi cloud answered {resp.status}")
                data = await resp.json(content_type=None)
        conf = data.get("confidence")
        return Transcript(text=(data.get("text") or "").strip(), language=str(data.get("language") or ""),
                          confidence=float(conf) if isinstance(conf, (int, float)) and not isinstance(conf, bool) else None,
                          duration_s=float(data.get("duration_s") or 0), model=str(data.get("model") or "munshi-cloud"))

    async def _stt_groq(self, cfg: SpeechConfig, audio, content_type, language, keyterms) -> Transcript:
        model = cfg.model or "whisper-large-v3-turbo"
        form = aiohttp.FormData()
        form.add_field("model", model)
        if language:
            form.add_field("language", language)
        if keyterms:
            form.add_field("prompt", "Shop terms: " + ", ".join(keyterms[:40]))
        form.add_field("file", audio, filename="speech" + _extension(content_type), content_type=content_type)
        data = await self._post("https://api.groq.com/openai/v1/audio/transcriptions", cfg, data=form)
        return Transcript(text=(data.get("text") or "").strip(), language=_iso(str(data.get("language", "") or language or "")),
                          duration_s=float(data.get("duration") or 0), model=model)

    async def _stt_azure(self, cfg: SpeechConfig, audio, content_type, language, keyterms) -> Transcript:
        if not cfg.region:
            raise SpeechNotConfigured("Set MUNSHI_STT_REGION for Azure Speech.")
        locale = _AZURE_STT_LOCALE.get(language, "ur-IN")
        url = f"https://{cfg.region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language={locale}&format=detailed"
        data = await self._post(url, cfg, data=audio, headers={"Content-Type": _AZURE_STT_TYPES[content_type], "Ocp-Apim-Subscription-Key": cfg.api_key}, auth=False)
        if data.get("RecognitionStatus") not in (None, "Success"):
            return Transcript(text="", language=language, confidence=None, model="azure-speech")
        best = (data.get("NBest") or [{}])[0]
        return Transcript(text=(best.get("Display") or data.get("DisplayText") or "").strip(), language=language, confidence=best.get("Confidence"),
                          duration_s=float(data.get("Duration", 0)) / 10_000_000, model="azure-speech")

    # ---------- Text to speech ----------
    async def synthesize(self, text: str, language: str, trace: Trace | None = None) -> Speech:
        cfg = self.config.tts_for(language)
        if not cfg.configured:
            raise SpeechNotConfigured("Text to speech is not configured on the server.")
        text = text.strip()[:MAX_TTS_CHARS]
        if not text:
            raise SpeechError("Nothing to say.")
        started = time.perf_counter()
        handler = {"xai": self._tts_xai, "openai": self._tts_openai, "azure": self._tts_azure,
                   "munshi-cloud": self._tts_munshi_cloud}.get(cfg.provider)
        if handler is None:
            raise SpeechNotConfigured(f"Unknown text-to-speech provider {cfg.provider!r}.")
        try:
            audio, content_type = await handler(cfg, text, language)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise SpeechError("The speech service did not respond.") from exc
        except SpeechError as exc:
            self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise
        self._record(trace, "tts", cfg, started, "ok", units=len(text))
        return Speech(audio, content_type, len(text), cfg.provider, int((time.perf_counter() - started) * 1000))

    async def _tts_xai(self, cfg: SpeechConfig, text, language):
        codec = cfg.audio_format if cfg.audio_format in {"mp3", "wav"} else "mp3"
        body = {"text": text, "language": "en" if language == "en" else "auto", "voice_id": cfg.voice or "eve",
                "speed": max(0.7, min(1.5, cfg.rate)), "output_format": {"codec": codec}}
        return await self._post("https://api.x.ai/v1/tts", cfg, json_body=body, binary=True), _CONTENT_TYPES[codec]

    def _openai_tts_request(self, cfg: SpeechConfig, text, language):
        codec = cfg.audio_format if cfg.audio_format in {"mp3", "wav", "opus", "aac", "flac"} else "mp3"
        body = {"model": cfg.model or "gpt-4o-mini-tts", "voice": cfg.voice or "coral", "input": text, "response_format": codec,
                "speed": max(0.25, min(4.0, cfg.rate)), "instructions": _tts_instructions(language)}
        return body, _CONTENT_TYPES[codec]

    async def _tts_openai(self, cfg: SpeechConfig, text, language):
        body, content_type = self._openai_tts_request(cfg, text, language)
        return await self._post("https://api.openai.com/v1/audio/speech", cfg, json_body=body, binary=True), content_type

    async def _tts_munshi_cloud(self, cfg: SpeechConfig, text, language):
        """A shop computer has no speech key: the Munshi cloud reads the answer aloud with its own voice (agentspeech.speak)."""
        async with contextlib.AsyncExitStack() as stack:
            resp = await self._open_munshi_cloud(stack, cfg, text, language)
            return await resp.read(), resp.headers.get("Content-Type", "audio/mpeg")

    async def _open_munshi_cloud(self, stack, cfg: SpeechConfig, text, language):
        base, agent_id = _cloud_link()
        session = await stack.enter_async_context(self._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)))
        resp = await stack.enter_async_context(session.post(
            base + "/api/agent/speak", json={"text": text, "language": language},
            headers={"Authorization": f"Bearer {cfg.api_key}", "X-Munshi-Agent": agent_id}))
        if resp.status == 501:
            raise SpeechNotConfigured("The Munshi server has no voice set up.")
        if resp.status >= 400:
            raise SpeechError(f"Munshi cloud answered {resp.status}")
        return resp

    async def _open_openai(self, stack, cfg: SpeechConfig, text, language):
        body, content_type = self._openai_tts_request(cfg, text, language)
        session = await stack.enter_async_context(self._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)))
        resp = await stack.enter_async_context(session.post("https://api.openai.com/v1/audio/speech", json=body,
                                                            headers={"Authorization": f"Bearer {cfg.api_key}"}))
        if resp.status >= 400:
            raise SpeechError(f"Speech provider answered {resp.status}: {scrub_secrets((await resp.text())[:300])}")
        return resp

    async def open_stream(self, text: str, language: str, trace: Trace | None = None) -> SpeechStream:
        """Like synthesize, but the audio is handed on as the provider produces it. Providers that cannot stream (xAI, Azure)
        are read whole and returned as one piece. The call's recorded time (tts_ms) is the time to the FIRST byte."""
        cfg = self.config.tts_for(language)
        opener = {"openai": self._open_openai, "munshi-cloud": self._open_munshi_cloud}.get(cfg.provider)
        if opener is None:
            speech = await self.synthesize(text, language, trace=trace)
            return SpeechStream(speech.content_type, speech.audio, None, None, speech.provider, speech.characters, speech.elapsed_ms)
        if not cfg.configured:
            raise SpeechNotConfigured("Text to speech is not configured on the server.")
        text = text.strip()[:MAX_TTS_CHARS]
        if not text:
            raise SpeechError("Nothing to say.")
        started = time.perf_counter()
        stack = contextlib.AsyncExitStack()
        try:
            resp = await opener(stack, cfg, text, language)
            content_type = (resp.headers.get("Content-Type") or "").split(";")[0] or "audio/mpeg"
            rest = resp.content.iter_any()
            first = b""
            async for first in rest:
                if first:
                    break
            if not first:
                raise SpeechError("The voice service sent no audio.")
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            await stack.aclose()
            self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise SpeechError("The speech service did not respond.") from exc
        except BaseException as exc:
            await stack.aclose()
            if isinstance(exc, SpeechError):
                self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise
        first_byte_ms = int((time.perf_counter() - started) * 1000)
        self._record(trace, "tts", cfg, started, "ok", units=len(text))
        return SpeechStream(content_type, first, rest, stack, cfg.provider, len(text), first_byte_ms)

    async def _tts_azure(self, cfg: SpeechConfig, text, language):
        if not cfg.region:
            raise SpeechNotConfigured("Set MUNSHI_TTS_REGION for Azure Speech.")
        locale = _AZURE_TTS_LOCALE.get(language, "ur-PK")
        voice = cfg.voice or _AZURE_TTS_VOICE.get(language, _AZURE_TTS_VOICE["ur"])
        rate = f"{round((cfg.rate - 1) * 100):+d}%"
        ssml = (f"<speak version='1.0' xml:lang='{locale}'><voice name='{escape(voice)}'><prosody rate='{rate}'>"
                f"{escape(text)}</prosody></voice></speak>")
        url = f"https://{cfg.region}.tts.speech.microsoft.com/cognitiveservices/v1"
        headers = {"Ocp-Apim-Subscription-Key": cfg.api_key, "Content-Type": "application/ssml+xml",
                   "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "munshi-cloud"}
        return await self._post(url, cfg, data=ssml.encode("utf-8"), headers=headers, binary=True, auth=False), "audio/mpeg"

    # ---------- Plumbing ----------
    async def _post(self, url, cfg: SpeechConfig, *, data=None, json_body=None, headers=None, binary=False, auth=True):
        headers = dict(headers or {})
        if auth:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        async with self._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)) as session:
            async with session.post(url, data=data, json=json_body, headers=headers) as resp:
                if resp.status >= 400:
                    raise SpeechError(f"Speech provider answered {resp.status}: {scrub_secrets((await resp.text())[:300])}")
                return await resp.read() if binary else await resp.json(content_type=None)

    def _record(self, trace, kind, cfg: SpeechConfig, started, status, units=0.0, error=""):
        if trace is None:
            return
        price = SPEECH_PRICES.get(f"{cfg.provider}:{kind}", 0.0)
        cost = units / 3600 * price if kind == "stt" else units / 1_000_000 * price
        ms = int((time.perf_counter() - started) * 1000)
        trace.add(CallRecord(kind, cfg.provider, cfg.model or cfg.voice or cfg.provider, status, total_ms=ms, cost_usd=round(cost, 6),
                             error=scrub_secrets(error)[:300], units=units))
        trace.time(f"{kind}_ms", ms)


_STT_PROMPT = ("The speaker is a shopkeeper in Pakistan and may speak Urdu, Roman Urdu, English or a mix of them in one sentence. "
               "Write Urdu in Urdu script; keep English words and numbers as spoken. Shop words: udhaar, khata, bikri, raqam, hisaab, stock, rupay.")


def _cloud_link() -> tuple[str, str]:
    base, agent_id = os.environ.get("MUNSHI_CLOUD_URL", "").rstrip("/"), os.environ.get("MUNSHI_CLOUD_AGENT_ID", "")
    if not (base and agent_id):
        raise SpeechNotConfigured("This shop computer is not linked to a Munshi account yet.")
    return base, agent_id


def _stt_prompt(keyterms: list[str]) -> str:
    return _STT_PROMPT + (" Names and items: " + ", ".join(t[:40] for t in keyterms[:40]) + "." if keyterms else "")


def _tts_instructions(language: str) -> str:
    if language == "en":
        return "Speak clearly and warmly in English at a natural conversational pace, as a helpful Pakistani shop assistant would."
    return ("Speak as a native Urdu speaker from Pakistan, warm and clear, at a natural conversational pace. "
            "Read Urdu script or Roman Urdu as Urdu, never as Hindi. Say English words and numbers the way Pakistanis say them.")


def _logprob_confidence(logprobs) -> float | None:
    """0..1 from OpenAI's per-token log probabilities: the mean token probability. None when the model sent none."""
    if not isinstance(logprobs, list):
        return None
    probs = [math.exp(min(0.0, float(t["logprob"]))) for t in logprobs if isinstance(t, dict) and isinstance(t.get("logprob"), (int, float))]
    return round(sum(probs) / len(probs), 3) if probs else None


_ISO = {"urdu": "ur", "english": "en", "punjabi": "pa", "panjabi": "pa", "pashto": "ps", "hindi": "hi"}


def _iso(name: str) -> str:
    name = (name or "").lower()
    return _ISO.get(name, name.split("-")[0][:2])


def _extension(content_type: str) -> str:
    return {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav", "audio/x-wav": ".wav",
            "audio/aac": ".aac", "audio/flac": ".flac"}.get(content_type.split(";")[0].strip(), ".webm")

"""Speech to text and text to speech behind one interface, with the provider chosen per direction.

Verified against official documentation (November 2026), see docs/AI_ARCHITECTURE.md §2:
  xAI    STT  POST https://api.x.ai/v1/stt  (multipart; model grok-voice-transcribe-2.0; Urdu listed; per-word confidence)
  xAI    TTS  POST https://api.x.ai/v1/tts  (JSON; no model id; voices eve, ara, rex, ...; Urdu, Punjabi, Pashto NOT listed)
  OpenAI STT  POST https://api.openai.com/v1/audio/transcriptions  (gpt-4o-transcribe, gpt-4o-mini-transcribe, whisper-1)
  OpenAI TTS  POST https://api.openai.com/v1/audio/speech          (gpt-4o-mini-tts)
  Azure  STT/TTS  regional Speech service; has native ur-PK, pa-IN and ps-AF voices

Choose with MUNSHI_STT_PROVIDER / MUNSHI_TTS_PROVIDER (xai | openai | azure | browser).
"browser" means the server does no speech work and the app uses the browser's Web Speech API.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

import aiohttp

from .aiconfig import SPEECH_PRICES, SpeechConfig
from .llm import CallRecord, Trace

MAX_AUDIO_BYTES = 10 * 1024 * 1024   # about 10 minutes of compressed speech; the phone sends far less
MAX_TTS_CHARS = 2_000

# BCP-47 tags used per provider for our languages.
_AZURE_LOCALES = {"ur": "ur-PK", "en": "en-PK", "pa": "pa-IN", "ps": "ps-AF"}
_AZURE_VOICES = {"ur": "ur-PK-UzmaNeural", "en": "en-IN-NeerjaNeural", "pa": "pa-IN-OjasNeural", "ps": "ps-AF-LatifaNeural"}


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


_CONTENT_TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav", "pcm": "audio/pcm", "opus": "audio/ogg", "aac": "audio/aac", "flac": "audio/flac"}


class SpeechService:
    def __init__(self, stt: SpeechConfig, tts: SpeechConfig, session_factory=None):
        self.stt_config, self.tts_config = stt, tts
        self._session_factory = session_factory or aiohttp.ClientSession

    @property
    def can_transcribe(self) -> bool:
        return self.stt_config.configured

    @property
    def can_speak(self) -> bool:
        return self.tts_config.configured

    def capabilities(self) -> dict:
        return {
            "stt": {"provider": self.stt_config.provider, "available": self.can_transcribe},
            "tts": {"provider": self.tts_config.provider, "available": self.can_speak, "voice": self.tts_config.voice},
        }

    # ---------- Speech to text ----------
    async def transcribe(self, audio: bytes, content_type: str, language: str | None = None, keyterms: list[str] | None = None,
                         trace: Trace | None = None) -> Transcript:
        cfg = self.stt_config
        if not self.can_transcribe:
            raise SpeechNotConfigured("Speech to text is not configured on the server.")
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError("The recording is empty or too long.")
        started = time.perf_counter()
        try:
            handler = {"xai": self._stt_xai, "openai": self._stt_openai, "azure": self._stt_azure}[cfg.provider]
            result = await handler(audio, content_type, language or cfg.language, keyterms or [])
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

    async def _stt_xai(self, audio, content_type, language, keyterms) -> Transcript:
        cfg = self.stt_config
        form = aiohttp.FormData()
        form.add_field("model", cfg.model or "grok-voice-transcribe-2.0")
        if language:
            form.add_field("language", language)
        for term in keyterms[:100]:
            form.add_field("keyterm", term[:50])
        form.add_field("file", audio, filename="speech" + _extension(content_type), content_type=content_type)  # must be last
        data = await self._post("https://api.x.ai/v1/stt", cfg, data=form)
        words = data.get("words") or []
        scores = [w["confidence"] for w in words if isinstance(w.get("confidence"), (int, float))]
        return Transcript(text=(data.get("text") or "").strip(), language=(data.get("language") or "").split("-")[0],
                          confidence=round(sum(scores) / len(scores), 3) if scores else None,
                          duration_s=float(data.get("duration") or 0), model=cfg.model or "grok-voice-transcribe-2.0", words=words)

    async def _stt_openai(self, audio, content_type, language, keyterms) -> Transcript:
        cfg = self.stt_config
        model = cfg.model or "gpt-4o-transcribe"
        form = aiohttp.FormData()
        form.add_field("model", model)
        if language:
            form.add_field("language", language)
        if keyterms:
            form.add_field("prompt", "Shop terms: " + ", ".join(keyterms[:40]))
        whisper = model.startswith("whisper")
        form.add_field("response_format", "verbose_json" if whisper else "json")
        if not whisper:
            form.add_field("include[]", "logprobs")
        form.add_field("file", audio, filename="speech" + _extension(content_type), content_type=content_type)
        data = await self._post("https://api.openai.com/v1/audio/transcriptions", cfg, data=form)
        confidence = None
        if data.get("logprobs"):
            import math
            probs = [math.exp(p["logprob"]) for p in data["logprobs"] if "logprob" in p]
            confidence = round(sum(probs) / len(probs), 3) if probs else None
        elif data.get("segments"):
            import math
            probs = [math.exp(s.get("avg_logprob", 0)) for s in data["segments"]]
            confidence = round(sum(probs) / len(probs), 3) if probs else None
        return Transcript(text=(data.get("text") or "").strip(), language=_iso(data.get("language", "")), confidence=confidence,
                          duration_s=float(data.get("duration") or 0), model=model)

    async def _stt_azure(self, audio, content_type, language, keyterms) -> Transcript:
        cfg = self.stt_config
        if not cfg.region:
            raise SpeechNotConfigured("Set MUNSHI_STT_REGION for Azure Speech.")
        locale = _AZURE_LOCALES.get(language, "ur-PK")
        url = f"https://{cfg.region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?language={locale}&format=detailed"
        data = await self._post(url, cfg, data=audio, headers={"Content-Type": content_type, "Ocp-Apim-Subscription-Key": cfg.api_key}, auth=False)
        best = (data.get("NBest") or [{}])[0]
        return Transcript(text=(best.get("Display") or data.get("DisplayText") or "").strip(), language=language,
                          confidence=best.get("Confidence"), duration_s=float(data.get("Duration", 0)) / 10_000_000, model="azure-speech")

    # ---------- Text to speech ----------
    async def synthesize(self, text: str, language: str, trace: Trace | None = None) -> Speech:
        cfg = self.tts_config
        if not self.can_speak:
            raise SpeechNotConfigured("Text to speech is not configured on the server.")
        text = text.strip()[:MAX_TTS_CHARS]
        if not text:
            raise SpeechError("Nothing to say.")
        started = time.perf_counter()
        try:
            handler = {"xai": self._tts_xai, "openai": self._tts_openai, "azure": self._tts_azure}[cfg.provider]
            audio, content_type = await handler(text, language)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise SpeechError("The speech service did not respond.") from exc
        except SpeechError as exc:
            self._record(trace, "tts", cfg, started, "error", error=str(exc))
            raise
        self._record(trace, "tts", cfg, started, "ok", units=len(text))
        return Speech(audio, content_type, len(text), cfg.provider, int((time.perf_counter() - started) * 1000))

    async def _tts_xai(self, text, language):
        cfg = self.tts_config
        codec = cfg.audio_format if cfg.audio_format in {"mp3", "wav"} else "mp3"
        body = {"text": text, "language": language or "auto", "voice_id": cfg.voice or "eve",
                "speed": max(0.7, min(1.5, cfg.rate)), "output_format": {"codec": codec}}
        audio = await self._post("https://api.x.ai/v1/tts", cfg, json_body=body, binary=True)
        return audio, _CONTENT_TYPES[codec]

    async def _tts_openai(self, text, language):
        cfg = self.tts_config
        codec = cfg.audio_format if cfg.audio_format in {"mp3", "wav", "opus", "aac", "flac"} else "mp3"
        body = {"model": cfg.model or "gpt-4o-mini-tts", "voice": cfg.voice or "coral", "input": text, "response_format": codec,
                "speed": max(0.25, min(4.0, cfg.rate)),
                "instructions": f"Speak naturally as a native {_LANGUAGE_NAMES.get(language, 'Urdu')} speaker from Pakistan, warm and clear."}
        audio = await self._post("https://api.openai.com/v1/audio/speech", cfg, json_body=body, binary=True)
        return audio, _CONTENT_TYPES[codec]

    async def _tts_azure(self, text, language):
        cfg = self.tts_config
        if not cfg.region:
            raise SpeechNotConfigured("Set MUNSHI_TTS_REGION for Azure Speech.")
        locale = _AZURE_LOCALES.get(language, "ur-PK")
        voice = cfg.voice or _AZURE_VOICES.get(language, _AZURE_VOICES["ur"])
        rate = f"{int((cfg.rate - 1) * 100):+d}%"
        ssml = (f"<speak version='1.0' xml:lang='{locale}'><voice name='{escape(voice)}'><prosody rate='{rate}'>"
                f"{escape(text)}</prosody></voice></speak>")
        url = f"https://{cfg.region}.tts.speech.microsoft.com/cognitiveservices/v1"
        headers = {"Ocp-Apim-Subscription-Key": cfg.api_key, "Content-Type": "application/ssml+xml",
                   "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "munshi-cloud"}
        audio = await self._post(url, cfg, data=ssml.encode(), headers=headers, binary=True, auth=False)
        return audio, "audio/mpeg"

    # ---------- Plumbing ----------
    async def _post(self, url, cfg: SpeechConfig, *, data=None, json_body=None, headers=None, binary=False, auth=True):
        headers = dict(headers or {})
        if auth:
            headers["Authorization"] = f"Bearer {cfg.api_key}"
        async with self._session_factory(timeout=aiohttp.ClientTimeout(total=cfg.timeout_s)) as session:
            async with session.post(url, data=data, json=json_body, headers=headers) as resp:
                if resp.status >= 400:
                    body = (await resp.text())[:300]
                    raise SpeechError(f"Speech provider answered {resp.status}: {body}")
                return await resp.read() if binary else await resp.json(content_type=None)

    def _record(self, trace, kind, cfg: SpeechConfig, started, status, units=0.0, error=""):
        if trace is None:
            return
        price = SPEECH_PRICES.get(f"{cfg.provider}:{kind}", 0.0)
        cost = units / 3600 * price if kind == "stt" else units / 1_000_000 * price
        trace.add(CallRecord(kind, cfg.provider, cfg.model or cfg.voice or cfg.provider, status, total_ms=int((time.perf_counter() - started) * 1000),
                             cost_usd=round(cost, 6), error=error[:300], units=units))
        trace.time(f"{kind}_ms", int((time.perf_counter() - started) * 1000))


_LANGUAGE_NAMES = {"ur": "Urdu", "en": "English", "pa": "Punjabi", "ps": "Pashto"}
_ISO = {"urdu": "ur", "english": "en", "punjabi": "pa", "panjabi": "pa", "pashto": "ps", "hindi": "hi"}


def _iso(name: str) -> str:
    name = (name or "").lower()
    return _ISO.get(name, name[:2])


def _extension(content_type: str) -> str:
    base = content_type.split(";")[0].strip()
    return {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav", "audio/x-wav": ".wav",
            "audio/aac": ".aac", "audio/flac": ".flac"}.get(base, ".webm")

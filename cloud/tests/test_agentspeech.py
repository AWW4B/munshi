"""The shop computer's voice through the cloud: /api/agent/speak (streamed) and /api/agent/transcribe, and the hub's munshi-cloud
speech provider end to end. No real provider is ever called: the OpenAI side is a fake session."""

from __future__ import annotations

import asyncio
import io
from dataclasses import replace

import aiohttp
import pytest
from munshi_cloud.aiconfig import AIConfig, SpeechConfig, for_shop_computer
from munshi_cloud.api import SPEECH
from munshi_cloud.speech import SpeechError, SpeechService, _logprob_confidence
from test_agentproxy import cloud_env  # noqa: F401

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
PIECES = [b"ID3-first-", b"second-", b"third"]


class FakeContent:
    def __init__(self, pieces, delay):
        self.pieces, self.delay = pieces, delay

    async def iter_any(self):
        for piece in self.pieces:
            await asyncio.sleep(self.delay)
            yield piece


class FakeResponse:
    def __init__(self, status=200, pieces=(), json_data=None, delay=0.02):
        self.status, self.headers, self._json = status, {"Content-Type": "audio/mpeg"}, json_data
        self.content = FakeContent(list(pieces), delay)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def text(self):
        return "bad"

    async def json(self, content_type=None):
        return self._json


class FakeSession:
    """Stands in for aiohttp.ClientSession; remembers what was posted."""
    posted: list = []

    def __init__(self, response_factory):
        self._make = response_factory

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def post(self, url, data=None, json=None, headers=None):
        FakeSession.posted.append({"url": url, "data": data, "json": json, "headers": headers})
        return self._make(url)


def openai_speech(response_factory) -> SpeechService:
    config = replace(AIConfig(), tts=SpeechConfig(provider="openai", voice="coral", model="gpt-4o-mini-tts"),
                     stt=SpeechConfig(provider="openai", model="gpt-4o-transcribe", language="ur"))
    return SpeechService(config, session_factory=lambda **kw: FakeSession(response_factory))


@pytest.fixture(autouse=True)
def _openai_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    FakeSession.posted = []


def good_provider(url):
    if url.endswith("/audio/speech"):
        return FakeResponse(pieces=PIECES)
    return FakeResponse(json_data={"text": "aaj ki bikri", "language": "urdu",
                                   "logprobs": [{"token": "a", "logprob": -0.1}, {"token": "b", "logprob": -0.3}]})


async def read_pieces(resp):
    return [bytes(c) async for c in resp.content.iter_any()]


def field_names(form):
    return [f[0]["name"] for f in form._fields]


# ------------------------------------------------------------------ the provider layer
def test_confidence_is_the_mean_token_probability():
    assert _logprob_confidence([{"logprob": 0.0}, {"logprob": -0.6931471805599453}]) == 0.75
    assert _logprob_confidence(None) is None and _logprob_confidence([]) is None


async def test_open_stream_hands_on_the_first_piece_then_the_rest():
    stream = await openai_speech(good_provider).open_stream("Salam", "ur")
    assert stream.content_type == "audio/mpeg" and stream.first_byte_ms >= 0
    assert [c async for c in stream.chunks()] == PIECES
    body = FakeSession.posted[0]["json"]
    assert body["response_format"] == "mp3" and body["voice"] == "coral" and "Urdu" in body["instructions"]


async def test_english_voice_instructions_are_english():
    await openai_speech(good_provider).open_stream("Hello", "en")
    assert "Urdu" not in FakeSession.posted[0]["json"]["instructions"]


async def test_open_stream_errors_before_any_audio():
    service = openai_speech(lambda url: FakeResponse(status=500))
    with pytest.raises(SpeechError):
        await service.open_stream("Salam", "ur")
    empty = openai_speech(lambda url: FakeResponse(pieces=[]))
    with pytest.raises(SpeechError):
        await empty.open_stream("Salam", "ur")


async def test_openai_transcription_asks_for_urdu_and_logprobs():
    heard = await openai_speech(good_provider).transcribe(WEBM, "audio/webm", language="ur", keyterms=["Ahmed"])
    assert heard.text == "aaj ki bikri" and heard.language == "ur" and heard.confidence == pytest.approx(0.8, abs=0.1)
    form = FakeSession.posted[0]["data"]
    names = field_names(form)
    assert {"model", "language", "include[]", "prompt", "file"} <= set(names) and names[-1] == "file"
    prompt = next(f[2] for f in form._fields if f[0]["name"] == "prompt")
    assert "Roman Urdu" in prompt and "Ahmed" in prompt


# ------------------------------------------------------------------ the cloud routes
async def test_speak_needs_the_agent_token(cloud_env):  # noqa: F811
    async with cloud_env._client.post(cloud_env._base + "/api/agent/speak", json={"text": "x", "language": "ur"}) as r:
        assert r.status == 401
    async with cloud_env._client.post(cloud_env._base + "/api/agent/transcribe", data=b"") as r:
        assert r.status == 401


async def test_speak_streams_the_audio_in_pieces(cloud_env):  # noqa: F811
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    async with cloud_env._client.post(cloud_env._base + "/api/agent/speak", json={"text": "Salam", "language": "ur"},
                                      headers=cloud_env.agent_headers()) as r:
        assert r.status == 200 and r.headers["Content-Type"] == "audio/mpeg" and "X-Munshi-Tts-First-Byte-Ms" in r.headers
        pieces = await read_pieces(r)
    assert b"".join(pieces) == b"".join(PIECES) and len(pieces) > 1
    events = cloud_env.store._one("SELECT message FROM agent_events WHERE event = 'tts'", ())
    assert "first_byte_ms=" in events["message"] and "Salam" not in events["message"]


async def test_speak_rejects_bad_input_and_unconfigured_voice(cloud_env):  # noqa: F811
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    async with cloud_env._client.post(cloud_env._base + "/api/agent/speak", json={"text": "", "language": "ur"}, headers=cloud_env.agent_headers()) as r:
        assert r.status == 400
    cloud_env.app[SPEECH] = openai_speech(lambda url: FakeResponse(status=500))
    async with cloud_env._client.post(cloud_env._base + "/api/agent/speak", json={"text": "x", "language": "ur"}, headers=cloud_env.agent_headers()) as r:
        assert r.status == 502


def audio_form(audio=WEBM, **fields):
    form = aiohttp.FormData()
    for key, value in fields.items():
        form.add_field(key, value)
    form.add_field("audio", io.BytesIO(audio), filename="a.webm", content_type="audio/webm")
    return form


async def test_transcribe_happy_path_and_nothing_stored(cloud_env):  # noqa: F811
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    async with cloud_env._client.post(cloud_env._base + "/api/agent/transcribe", data=audio_form(language="ur", keyterms='["Ahmed"]'),
                                      headers=cloud_env.agent_headers()) as r:
        assert r.status == 200
        body = await r.json()
    assert body["text"] == "aaj ki bikri" and body["language"] == "ur" and 0.7 < body["confidence"] <= 1
    row = cloud_env.store._one("SELECT message FROM agent_events WHERE event = 'stt'", ())
    assert "bikri" not in row["message"]


async def test_transcribe_refuses_non_audio_oversize_and_unconfigured(cloud_env):  # noqa: F811
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    url, headers = cloud_env._base + "/api/agent/transcribe", cloud_env.agent_headers()
    async with cloud_env._client.post(url, data=audio_form(b"not audio at all"), headers=headers) as r:
        assert r.status == 415
    async with cloud_env._client.post(url, data=audio_form(WEBM + b"\0" * (10 * 1024 * 1024)), headers=headers) as r:
        assert r.status == 413
    cloud_env.app[SPEECH] = SpeechService(replace(AIConfig(), stt=SpeechConfig(provider="browser")))
    async with cloud_env._client.post(url, data=audio_form(), headers=headers) as r:
        assert r.status == 501


# ------------------------------------------------------------------ a shop computer, end to end
@pytest.fixture
def hub(cloud_env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MUNSHI_CLOUD_URL", cloud_env._base)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_ID", cloud_env.agent_id)
    monkeypatch.setenv("MUNSHI_CLOUD_AGENT_TOKEN", cloud_env.agent_token)
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    return SpeechService(for_shop_computer(AIConfig()))


async def test_a_shop_computer_hears_and_speaks_through_the_cloud(cloud_env, hub):  # noqa: F811
    assert hub.can_transcribe and hub.can_speak
    heard = await hub.transcribe(WEBM, "audio/webm", language="ur", keyterms=["Ahmed"])
    assert heard.text == "aaj ki bikri" and heard.provider == "munshi-cloud" and heard.confidence and heard.confidence > 0.7
    stream = await hub.open_stream("Salam", "ur")
    pieces = [c async for c in stream.chunks()]
    assert b"".join(pieces) == b"".join(PIECES) and stream.provider == "munshi-cloud"
    whole = await hub.synthesize("Salam", "ur")
    assert whole.audio == b"".join(PIECES)


async def test_an_unlinked_shop_computer_says_so(monkeypatch):
    for name in ("MUNSHI_CLOUD_URL", "MUNSHI_CLOUD_AGENT_ID", "MUNSHI_CLOUD_AGENT_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    hub = SpeechService(for_shop_computer(AIConfig()))
    assert not hub.can_transcribe and not hub.can_speak


async def test_the_apps_synthesize_route_streams(cloud_env):  # noqa: F811
    cloud_env.app[SPEECH] = openai_speech(good_provider)
    headers = {"Authorization": f"Bearer {cloud_env.owner_token}"}
    async with cloud_env._client.post(cloud_env._base + "/api/speech/synthesize", json={"text": "Salam", "language": "ur"}, headers=headers) as r:
        assert r.status == 200 and "X-Munshi-Tts-First-Byte-Ms" in r.headers
        pieces = await read_pieces(r)
    assert b"".join(pieces) == b"".join(PIECES) and len(pieces) > 1

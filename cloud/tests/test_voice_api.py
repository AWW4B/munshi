import aiohttp
import pytest
from conftest import FakeLLM
from harness import make_env  # noqa: F401  (fixture)
from munshi_cloud.api import STORE
from munshi_cloud.llm import CallRecord
from munshi_cloud.speech import SpeechError, SpeechNotConfigured, SpeechStream, Transcript

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


class FakeSpeech:
    def __init__(self, transcript=None, can_transcribe=True, tts=True, tts_error=None):
        self.transcript, self._stt, self._tts, self.tts_error = transcript, can_transcribe, tts, tts_error
        self.heard, self.spoken = [], []

    @property
    def can_transcribe(self):
        return self._stt

    def capabilities(self):
        return {"stt": {"provider": "fake", "available": self._stt}, "tts": {"provider": "fake", "available": self._tts, "languages": ["ur", "en"] if self._tts else []}}

    async def transcribe(self, audio, content_type, language=None, keyterms=None, trace=None):
        self.heard.append((len(audio), content_type, language, keyterms))
        if isinstance(self.transcript, Exception):
            raise self.transcript
        if trace is not None:
            trace.add(CallRecord("stt", "fake", "fake-stt", "ok", total_ms=40, units=2.0))
            trace.time("stt_ms", 40)
        return self.transcript

    async def synthesize(self, text, language, trace=None):
        if not self._tts:
            raise SpeechNotConfigured("off")
        if self.tts_error:
            raise self.tts_error
        self.spoken.append((text, language))
        call = CallRecord("tts", "fake", "eve", "ok", total_ms=120, cost_usd=0.001, units=len(text))
        if trace is not None:
            trace.add(call)

        class Out:
            audio, content_type = b"\xff\xfbfake-mp3", "audio/mpeg"
        return Out()

    async def open_stream(self, text, language, trace=None):
        out = await self.synthesize(text, language, trace=trace)
        return SpeechStream(out.content_type, out.audio, None, None, "fake", len(text), 5)


def audio_form(body=WEBM, content_type="audio/webm", **fields):
    form = aiohttp.FormData()
    for k, v in fields.items():
        form.add_field(k, v)
    form.add_field("audio", body, filename="speech.webm", content_type=content_type)
    return form


async def post_audio(env, form, token=None):
    headers = {"Authorization": f"Bearer {token or env.token}"}
    async with env.http.post(env.url + "/api/ask/voice", data=form, headers=headers) as r:
        return r.status, await r.json()


async def test_a_clear_recording_is_transcribed_and_answered_with_the_measured_confidence_kept(make_env):
    speech = FakeSpeech(Transcript(text="sales today", language="en", confidence=0.92, duration_s=2.0, provider="fake", model="fake-stt"))
    env = await make_env(FakeLLM(), speech=speech)
    status, out = await post_audio(env, audio_form(language="en"))
    assert status == 200 and out["kind"] == "result" and "Rs 24,000" in out["answer"]
    assert speech.heard[0][1] == "audio/webm" and speech.heard[0][2] == "en" and "udhaar" in speech.heard[0][3]       # keyterms are sent
    row = env.row(out["request_id"])
    assert row["channel"] == "voice" and row["transcript"] == "sales today" and row["stt_confidence"] == 0.92 and row["stt_ms"] == 40
    assert out["confidence"]["stt"] == {"value": 0.92, "source": "measured (speech provider)"}
    assert {c["component"] for c in env.app[STORE]._all("SELECT component FROM ai_calls WHERE request_id = ?", (out["request_id"],))} == {"stt"}


async def test_a_doubtful_transcription_is_read_back_instead_of_acted_on(make_env):
    speech = FakeSpeech(Transcript(text="aaj ki bikri", language="ur", confidence=0.41, provider="fake"))
    env = await make_env(FakeLLM(), speech=speech)
    status, out = await post_audio(env, audio_form())
    assert out["kind"] == "confirm" and out["reasons"] == ["transcription"] and out["heard"] == "aaj ki bikri" and env.queries == []
    assert out["answer"].startswith("Kya aap yeh keh rahe hain")
    status, out = await env.call("POST", "/api/ask", {"question": "", "confirm_token": out["confirm_token"], "confirm": True, "thread_id": out["thread_id"]})
    assert out["kind"] == "result" and len(env.queries) == 1


async def test_a_transcription_with_no_confidence_is_not_treated_as_doubtful(make_env):
    speech = FakeSpeech(Transcript(text="sales today", language="en", confidence=None, provider="fake"))
    env = await make_env(FakeLLM(), speech=speech)
    status, out = await post_audio(env, audio_form())
    assert out["kind"] == "result" and out["confidence"]["stt"] is None                # unknown is reported as unknown, never as a number


async def test_silence_gets_the_help_text_not_an_error(make_env):
    speech = FakeSpeech(Transcript(text="", language="ur", provider="fake"))
    env = await make_env(FakeLLM(), speech=speech)
    status, out = await post_audio(env, audio_form())
    assert status == 200 and out["kind"] == "message" and out["answer"].startswith("میں آپ کی دکان")


async def test_provider_failure_is_a_clean_502_with_the_text_fallback_flag_in_the_log(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech(SpeechError("The speech service did not respond.")))
    status, out = await post_audio(env, audio_form())
    assert status == 502 and "did not respond" in out["error"]
    assert env.app[STORE]._one("SELECT status FROM ai_requests")["status"] == "error"


async def test_upload_validation(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech(Transcript(text="x")))
    assert (await post_audio(env, audio_form(body=b"this is plain text, not audio")))[0] == 415
    assert (await post_audio(env, audio_form(body=b"")))[0] == 415
    status, _ = await post_audio(env, audio_form(shop_id="not-a-shop"))
    assert status == 404
    async with env.http.post(env.url + "/api/ask/voice", json={"x": 1}, headers={"Authorization": f"Bearer {env.token}"}) as r:
        assert r.status == 400
    async with env.http.post(env.url + "/api/ask/voice", data=audio_form()) as r:
        assert r.status == 401


async def test_voice_is_501_when_no_provider_is_configured(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech(can_transcribe=False))
    assert (await post_audio(env, audio_form()))[0] == 501


@pytest.mark.parametrize("head", [b"OggS", b"RIFF", b"fLaC", b"ID3", b"\xff\xfb"])
async def test_recognised_audio_signatures_are_accepted(make_env, head):
    env = await make_env(FakeLLM(), speech=FakeSpeech(Transcript(text="sales today", provider="fake")))
    assert (await post_audio(env, audio_form(body=head + b"\x00" * 32)))[0] == 200


async def test_mp4_audio_is_accepted(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech(Transcript(text="sales today", provider="fake")))
    assert (await post_audio(env, audio_form(body=b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 16, content_type="audio/mp4")))[0] == 200


# ------------------------------------------------------------------ text to speech


async def test_speech_status_reports_what_is_available(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech())
    status, out = await env.call("GET", "/api/speech")
    assert status == 200 and out["stt"]["available"] is True and out["tts"]["languages"] == ["ur", "en"]


async def test_synthesis_returns_audio_and_attaches_cost_and_timing_to_the_request(make_env):
    speech = FakeSpeech()
    env = await make_env(FakeLLM(), speech=speech)
    _, answer = await env.ask("sales today")
    async with env.http.post(env.url + "/api/speech/synthesize", json={"text": answer["answer"], "language": "en", "request_id": answer["request_id"]},
                             headers={"Authorization": f"Bearer {env.token}"}) as r:
        assert r.status == 200 and r.headers["Content-Type"] == "audio/mpeg" and r.headers["Cache-Control"] == "no-store" and (await r.read()).startswith(b"\xff\xfb")
    row = env.row(answer["request_id"])
    assert row["tts_ms"] == 120 and row["tts_chars"] == len(answer["answer"]) and row["cost_usd"] == pytest.approx(0.001)
    assert speech.spoken[0][1] == "en"


async def test_synthesis_for_someone_elses_request_does_not_touch_that_request(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech())
    _, answer = await env.ask("sales today")
    env.add_user("viewer-x", "viewer")
    other = await env.login("viewer-x")
    async with env.http.post(env.url + "/api/speech/synthesize", json={"text": "hi", "language": "en", "request_id": answer["request_id"]},
                             headers={"Authorization": f"Bearer {other}"}) as r:
        assert r.status == 200
    assert env.row(answer["request_id"])["tts_ms"] is None


@pytest.mark.parametrize("body", [{"text": "", "language": "en"}, {"text": "hi", "language": "fr"}, {"text": "x" * 2001, "language": "en"}, {"language": "en"}])
async def test_synthesis_validation(make_env, body):
    env = await make_env(FakeLLM(), speech=FakeSpeech())
    assert (await env.call("POST", "/api/speech/synthesize", body))[0] == 400


async def test_synthesis_not_configured_and_provider_errors(make_env):
    env = await make_env(FakeLLM(), speech=FakeSpeech(tts=False))
    assert (await env.call("POST", "/api/speech/synthesize", {"text": "hi", "language": "ur"}))[0] == 501
    env2 = await make_env(FakeLLM(), speech=FakeSpeech(tts_error=SpeechError("provider answered 500")))
    status, out = await env2.call("POST", "/api/speech/synthesize", {"text": "hi", "language": "ur"})
    assert status == 502 and "500" in out["error"]

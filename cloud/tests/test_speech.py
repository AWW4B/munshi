import pytest
from munshi_cloud.aiconfig import load_ai_config
from munshi_cloud.llm import Trace
from munshi_cloud.speech import MAX_AUDIO_BYTES, SpeechError, SpeechNotConfigured, SpeechService


class FakeResponse:
    def __init__(self, status, payload):
        self.status, self.payload = status, payload

    async def text(self):
        return self.payload if isinstance(self.payload, str) else str(self.payload)

    async def json(self, content_type=None):
        return self.payload

    async def read(self):
        return self.payload if isinstance(self.payload, bytes) else b"audio-bytes"


class FakeSession:
    """Replaces aiohttp.ClientSession: records every POST and replays scripted responses (no network)."""

    requests: list[dict] = []
    responses: list = []

    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def post(self, url, data=None, json=None, headers=None):
        fields = [(opts["name"], value) for opts, _h, value in data._fields] if hasattr(data, "_fields") else None
        FakeSession.requests.append({"url": url, "headers": headers or {}, "json": json, "form": fields, "data": data if fields is None else None})
        status, payload = FakeSession.responses.pop(0) if FakeSession.responses else (200, {})
        outer = FakeResponse(status, payload)

        class Ctx:
            async def __aenter__(self_inner):
                return outer

            async def __aexit__(self_inner, *exc):
                return False

        return Ctx()


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    FakeSession.requests, FakeSession.responses = [], []
    for name in ("XAI_API_KEY", "GROQ_API_KEY", "AZURE_SPEECH_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def service(monkeypatch, env=None, keys=("XAI_API_KEY",)):
    for k in keys:
        monkeypatch.setenv(k, "test-key-" + k.lower())
    return SpeechService(load_ai_config(env or {}), session_factory=FakeSession)


XAI_STT = (200, {"text": "aaj ki bikri", "language": "ur", "duration": 3.5,
                 "words": [{"text": "aaj", "confidence": 0.9}, {"text": "ki", "confidence": 0.7}, {"text": "bikri", "confidence": 0.8}, {"text": "x"}]})


async def test_xai_transcription_request_shape_and_measured_confidence(monkeypatch):
    svc = service(monkeypatch)
    FakeSession.responses = [XAI_STT]
    trace = Trace()
    result = await svc.transcribe(b"webm-bytes", "audio/webm;codecs=opus", language="ur", keyterms=["udhaar", "Panadol"], trace=trace)
    request = FakeSession.requests[0]
    assert request["url"] == "https://api.x.ai/v1/stt" and request["headers"]["Authorization"] == "Bearer test-key-xai_api_key"
    names = [name for name, _ in request["form"]]
    assert names == ["model", "language", "keyterm", "keyterm", "file"] and names[-1] == "file"     # the xAI requirement: file last
    assert dict(request["form"])["model"] == "grok-voice-transcribe-2.0" and dict(request["form"])["language"] == "ur"
    assert result.text == "aaj ki bikri" and result.language == "ur" and result.confidence == pytest.approx(0.8)   # mean of word confidences
    assert result.provider == "xai" and result.duration_s == 3.5
    call = trace.calls[0]
    assert call.component == "stt" and call.units == 3.5 and call.cost_usd == pytest.approx(3.5 / 3600 * 0.10, abs=1e-6) and trace.timings["stt_ms"] >= 0


async def test_languages_xai_does_not_list_are_sent_without_a_hint(monkeypatch):
    svc = service(monkeypatch)
    FakeSession.responses = [(200, {"text": "x", "language": "ps"})]
    result = await svc.transcribe(b"a", "audio/webm", language="ps")
    assert "language" not in dict(FakeSession.requests[0]["form"]) and result.confidence is None   # no word confidences: unknown, not zero


async def test_pashto_and_punjabi_go_to_azure_when_it_is_configured_and_the_clip_is_ogg(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_STT_REGION": "uaenorth"}, keys=("XAI_API_KEY", "AZURE_SPEECH_KEY"))
    FakeSession.responses = [(200, {"RecognitionStatus": "Success", "NBest": [{"Display": "نن څومره خرڅلاو", "Confidence": 0.91}], "Duration": 20_000_000})]
    result = await svc.transcribe(b"ogg-bytes", "audio/ogg;codecs=opus", language="ps")
    request = FakeSession.requests[0]
    assert request["url"].startswith("https://uaenorth.stt.speech.microsoft.com/") and "language=ps-AF" in request["url"]
    assert request["headers"]["Content-Type"] == "audio/ogg; codecs=opus" and request["headers"]["Ocp-Apim-Subscription-Key"] == "test-key-azure_speech_key"
    assert request["data"] == b"ogg-bytes" and "Authorization" not in request["headers"]
    assert result.provider == "azure" and result.confidence == 0.91 and result.duration_s == 2.0


async def test_azure_cannot_read_webm_so_those_clips_stay_on_xai(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_STT_REGION": "uaenorth"}, keys=("XAI_API_KEY", "AZURE_SPEECH_KEY"))
    FakeSession.responses = [(200, {"text": "x"})]
    result = await svc.transcribe(b"a", "audio/webm", language="pa")
    assert FakeSession.requests[0]["url"] == "https://api.x.ai/v1/stt" and result.provider == "xai"


async def test_urdu_and_english_always_use_the_default_stt_provider(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_STT_REGION": "uaenorth"}, keys=("XAI_API_KEY", "AZURE_SPEECH_KEY"))
    FakeSession.responses = [(200, {"text": "a"}), (200, {"text": "b"})]
    await svc.transcribe(b"a", "audio/ogg", language="ur")
    await svc.transcribe(b"a", "audio/ogg", language=None)
    assert all(r["url"] == "https://api.x.ai/v1/stt" for r in FakeSession.requests)


async def test_openai_gpt_transcribe_uses_the_plural_languages_field_and_reports_no_confidence(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_STT_PROVIDER": "openai", "MUNSHI_STT_MODEL": "gpt-transcribe"}, keys=("OPENAI_API_KEY",))
    FakeSession.responses = [(200, {"text": "hello", "languages": ["en"]})]
    result = await svc.transcribe(b"a", "audio/mp4", language="en", keyterms=["Panadol"])
    form = dict(FakeSession.requests[0]["form"])
    assert FakeSession.requests[0]["url"] == "https://api.openai.com/v1/audio/transcriptions"
    assert form["languages"] == "en" and "language" not in form and form["model"] == "gpt-transcribe" and "Panadol" in form["prompt"]
    assert result.confidence is None and result.language == "en"


async def test_groq_whisper_large_v3_turbo_transcription_request(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_STT_PROVIDER": "groq", "MUNSHI_STT_MODEL": "whisper-large-v3-turbo"}, keys=("GROQ_API_KEY",))
    FakeSession.responses = [(200, {"text": "aaj ki bikri", "language": "ur"})]
    trace = Trace()
    result = await svc.transcribe(b"webm-bytes", "audio/webm", language="ur", keyterms=["Panadol"], trace=trace)
    request = FakeSession.requests[0]
    form = dict(request["form"])
    assert request["url"] == "https://api.groq.com/openai/v1/audio/transcriptions"
    assert request["headers"]["Authorization"] == "Bearer test-key-groq_api_key"
    assert form["model"] == "whisper-large-v3-turbo" and form["language"] == "ur" and "Panadol" in form["prompt"]
    assert result.text == "aaj ki bikri" and result.language == "ur" and result.provider == "groq"
    assert trace.calls[0].component == "stt" and trace.calls[0].provider == "groq"


async def test_transcription_errors_are_clean_and_secret_free(monkeypatch):
    svc = service(monkeypatch)
    FakeSession.responses = [(401, "invalid key sk-abcdefghijklmnop1234")]
    trace = Trace()
    with pytest.raises(SpeechError) as error:
        await svc.transcribe(b"a", "audio/webm", trace=trace)
    assert "sk-abcdefghijklmnop" not in str(error.value) and "401" in str(error.value)
    assert trace.calls[0].status == "error" and "sk-abcdefghijklmnop" not in trace.calls[0].error


async def test_unconfigured_and_oversized_input(monkeypatch):
    svc = SpeechService(load_ai_config({}), session_factory=FakeSession)
    with pytest.raises(SpeechNotConfigured):
        await svc.transcribe(b"a", "audio/webm")
    with pytest.raises(SpeechNotConfigured):
        await svc.synthesize("hello", "en")
    assert not svc.can_transcribe and not svc.can_speak and svc.capabilities()["tts"]["languages"] == []
    configured = service(monkeypatch)
    for audio in (b"", b"x" * (MAX_AUDIO_BYTES + 1)):
        with pytest.raises(SpeechError):
            await configured.transcribe(audio, "audio/webm")
    assert FakeSession.requests == []


# ------------------------------------------------------------------ text to speech


async def test_xai_tts_request_shape_and_language_handling(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_TTS_RATE": "2.0", "MUNSHI_TTS_VOICE": "ara"})
    FakeSession.responses = [(200, b"mp3-bytes"), (200, b"mp3-bytes")]
    trace = Trace()
    speech = await svc.synthesize("Today's sales are Rs 24,000", "en", trace=trace)
    await svc.synthesize("آج کی بکری", "ur")
    english, urdu = FakeSession.requests
    assert english["url"] == "https://api.x.ai/v1/tts" and english["headers"]["Authorization"].startswith("Bearer ")
    assert english["json"] == {"text": "Today's sales are Rs 24,000", "language": "en", "voice_id": "ara", "speed": 1.5, "output_format": {"codec": "mp3"}}   # speed clamped to 1.5
    assert urdu["json"]["language"] == "auto"      # xAI does not list Urdu, so it is not named
    assert speech.content_type == "audio/mpeg" and speech.characters == 27 and speech.provider == "xai"
    call = trace.calls[0]
    assert call.component == "tts" and call.units == 27 and call.cost_usd == pytest.approx(27 / 1_000_000 * 15, abs=1e-6)


async def test_azure_tts_ssml_is_escaped_and_voices_follow_the_language(monkeypatch):
    env = {"MUNSHI_TTS_ROUTES": "en:xai,ur:azure,ps:azure,pa:azure", "MUNSHI_TTS_REGION": "uaenorth", "MUNSHI_TTS_RATE": "1.2"}
    svc = service(monkeypatch, env, keys=("XAI_API_KEY", "AZURE_SPEECH_KEY"))
    FakeSession.responses = [(200, b"a")] * 3
    await svc.synthesize("Tom & Jerry <b>5 > 3</b>", "ur")
    await svc.synthesize("نن", "ps")
    await svc.synthesize("اج", "pa")
    urdu, pashto, punjabi = FakeSession.requests
    ssml = urdu["data"].decode("utf-8")
    assert urdu["url"] == "https://uaenorth.tts.speech.microsoft.com/cognitiveservices/v1"
    assert "Tom &amp; Jerry &lt;b&gt;5 &gt; 3&lt;/b&gt;" in ssml and "<b>" not in ssml                         # text can never inject markup
    assert "ur-PK-UzmaNeural" in ssml and "xml:lang='ur-PK'" in ssml and "rate='+20%'" in ssml
    assert "ps-AF-LatifaNeural" in pashto["data"].decode("utf-8")
    assert "ur-PK-UzmaNeural" in punjabi["data"].decode("utf-8")                                              # Shahmukhi goes to the Urdu voice
    assert urdu["headers"]["Ocp-Apim-Subscription-Key"] == "test-key-azure_speech_key" and "Authorization" not in urdu["headers"]
    assert urdu["headers"]["Content-Type"] == "application/ssml+xml"


async def test_routes_send_each_language_to_its_provider_and_report_what_is_available(monkeypatch):
    env = {"MUNSHI_TTS_ROUTES": "en:xai,ur:azure", "MUNSHI_TTS_REGION": "uaenorth"}
    svc = service(monkeypatch, env, keys=("XAI_API_KEY", "AZURE_SPEECH_KEY"))
    assert svc.tts_languages() == ["ur", "en", "pa", "ps"] and svc.capabilities()["tts"]["available"] is True
    FakeSession.responses = [(200, b"a"), (200, b"a")]
    await svc.synthesize("hello", "en")
    await svc.synthesize("سلام", "ur")
    assert FakeSession.requests[0]["url"].startswith("https://api.x.ai/") and FakeSession.requests[1]["url"].startswith("https://uaenorth.tts.speech")


async def test_a_route_to_a_provider_without_credentials_is_unavailable_not_fatal(monkeypatch):
    svc = service(monkeypatch, {"MUNSHI_TTS_ROUTES": "ur:azure", "MUNSHI_TTS_REGION": "uaenorth"}, keys=("XAI_API_KEY",))   # no Azure key
    assert "ur" not in svc.tts_languages() and "en" in svc.tts_languages()
    with pytest.raises(SpeechNotConfigured):
        await svc.synthesize("سلام", "ur")


async def test_tts_input_is_trimmed_and_empty_text_refused(monkeypatch):
    svc = service(monkeypatch)
    FakeSession.responses = [(200, b"a")]
    await svc.synthesize("x" * 5000, "en")
    assert len(FakeSession.requests[0]["json"]["text"]) == 2000
    with pytest.raises(SpeechError):
        await svc.synthesize("   ", "en")

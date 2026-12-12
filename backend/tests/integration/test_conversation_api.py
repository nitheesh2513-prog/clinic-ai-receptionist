"""Integration tests for conversation API endpoints and Phase 2 voice pipeline bridge."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_conversation_manager, get_stt_service, get_tts_service
from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.core.exceptions import LLMAuthenticationError, LLMMalformedResponseError, LLMTimeoutError
from app.main import create_application
from app.services.stt_service import STTService
from app.services.tts_service import TTSService
from app.voice.stt_base import STTResult
from app.voice.tts_base import TTSResult


class _MockLLM:
    def __init__(self, reply: str = "Vanakkam! Epdi help pannalaam?", error: Exception | None = None) -> None:
        self._reply = reply
        self._error = error

    async def generate(self, messages, *, system_prompt: str, tools=None):
        if self._error is not None:
            raise self._error
        from app.integrations.llm.base import LLMResponse

        return LLMResponse(
            text=self._reply,
            provider="gemini",
            model="gemini-2.5-flash",
            latency_ms=10.0,
        )

    async def health_check(self) -> bool:
        return True


class _MockSTT:
    async def transcribe(self, audio_bytes: bytes, **kwargs) -> STTResult:
        return STTResult(
            text="Vanakkam! Clinic timings enna?",
            language_code="ta-IN",
            provider="sarvam",
            model="saaras:v4",
            mode="codemix",
            request_id="req-1",
            latency_ms=15.0,
        )

    async def health_check(self) -> bool:
        return True


class _MockTTS:
    async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
        return TTSResult(
            audio_bytes=b"ID3-synthesized-reply",
            content_type="audio/mpeg",
            audio_format="mp3",
            sample_rate=44100,
            provider="fish_audio",
            model="s2.1-pro",
            voice_id=None,
            language=language,
            text_length=len(text),
            latency_ms=20.0,
        )

    async def health_check(self) -> bool:
        return True


def _make_client(llm_error: Exception | None = None) -> TestClient:
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)
    store = InMemoryConversationStore(max_history_messages=20)
    app.state.conversation_store = store
    llm = _MockLLM(error=llm_error)

    app.dependency_overrides[get_conversation_manager] = lambda: ConversationManager(
        llm_provider=llm,
        store=store,
        settings=settings,
    )
    app.dependency_overrides[get_stt_service] = lambda: STTService(provider=_MockSTT(), settings=settings)
    app.dependency_overrides[get_tts_service] = lambda: TTSService(provider=_MockTTS(), settings=settings)
    return TestClient(app)


def test_conversation_message_reset_and_health() -> None:
    """Verify /message, /reset, and /health endpoints work end-to-end."""
    with _make_client() as client:
        health = client.get("/api/v1/conversation/health")
        assert health.status_code == 200
        assert health.json()["llm_provider"] == "gemini"

        r1 = client.post(
            "/api/v1/conversation/message",
            json={"session_id": "call-1", "message": "Vanakkam!", "language": "ta-en"},
        )
        assert r1.status_code == 200
        assert r1.json()["history_length"] == 2
        assert r1.json()["reply_text"] == "Vanakkam! Epdi help pannalaam?"

        reset = client.post(
            "/api/v1/conversation/reset",
            json={"session_id": "call-1"},
        )
        assert reset.status_code == 200
        assert reset.json()["cleared"] is True


def test_conversation_validation_and_provider_error_mapping() -> None:
    """Verify empty message, invalid session_id, timeout, auth error, and malformed LLM response."""
    with _make_client() as client:
        r_empty = client.post(
            "/api/v1/conversation/message",
            json={"session_id": "s1", "message": "   "},
        )
        r_bad_sess = client.post(
            "/api/v1/conversation/message",
            json={"session_id": "bad session!", "message": "Hi"},
        )
    assert r_empty.status_code == 422
    assert r_bad_sess.status_code == 422

    for exc, expected_code in (
        (LLMTimeoutError(), 504),
        (LLMAuthenticationError(), 502),
        (LLMMalformedResponseError(), 502),
    ):
        with _make_client(llm_error=exc) as err_client:
            res = err_client.post(
                "/api/v1/conversation/message",
                json={"session_id": "s1", "message": "Hello"},
            )
            assert res.status_code == expected_code


def test_phase2_stt_to_conversation_to_phase2_tts_bridge() -> None:
    """Verify Sarvam STT transcript -> ConversationManager -> Fish Audio TTS round-trip."""
    with _make_client() as client:
        stt_resp = client.post(
            "/api/v1/voice/stt",
            files={"file": ("patient.wav", b"RIFF-audio", "audio/wav")},
            data={"language": "ta-en"},
        )
        assert stt_resp.status_code == 200
        transcript = stt_resp.json()["text"]

        conv_resp = client.post(
            "/api/v1/conversation/message",
            json={"session_id": "voice-sess-1", "message": transcript, "language": "ta-en"},
        )
        assert conv_resp.status_code == 200
        reply_text = conv_resp.json()["reply_text"]

        tts_resp = client.post(
            "/api/v1/voice/tts",
            json={"text": reply_text, "language": "ta-en"},
        )
        assert tts_resp.status_code == 200
        assert tts_resp.content == b"ID3-synthesized-reply"
        assert tts_resp.headers["content-type"] == "audio/mpeg"

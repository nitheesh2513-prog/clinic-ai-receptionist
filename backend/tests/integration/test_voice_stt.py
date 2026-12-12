"""Integration tests for POST /api/v1/voice/stt."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_stt_service
from app.core.config import Settings
from app.core.exceptions import (
    STTAuthenticationError,
    STTRateLimitError,
    STTTimeoutError,
    STTUnavailableError,
)
from app.main import create_application
from app.services.stt_service import STTService
from app.voice.stt_base import STTResult


class _MockSuccessSTTProvider:
    async def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        content_type: str,
        language_code: str | None = None,
        mode: str = "transcribe",
        prompt: str | None = None,
    ) -> STTResult:
        return STTResult(
            text="Vanakkam! Enga clinic-ku welcome.",
            language_code=language_code or "ta-IN",
            provider="sarvam",
            model="saaras:v4",
            mode=mode,
            request_id="req-stt-123",
            latency_ms=18.2,
        )

    async def health_check(self) -> bool:
        return True


def _make_client(settings: Settings | None = None, provider=None) -> TestClient:
    resolved_settings = settings or Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=resolved_settings)
    if provider is not None:
        app.dependency_overrides[get_stt_service] = lambda: STTService(
            provider=provider,
            settings=resolved_settings,
        )
    return TestClient(app)


def test_stt_endpoint_returns_normalized_transcription() -> None:
    """Verify POST /api/v1/voice/stt accepts WAV audio and returns STTResponse."""
    with _make_client(provider=_MockSuccessSTTProvider()) as client:
        response = client.post(
            "/api/v1/voice/stt",
            files={"file": ("sample.wav", b"RIFF-fake-wav-data", "audio/wav")},
            data={"language": "ta-en"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "Vanakkam! Enga clinic-ku welcome."
    assert body["language_code"] == "ta-IN"
    assert body["provider"] == "sarvam"
    assert body["model"] == "saaras:v4"
    assert body["mode"] == "codemix"
    assert body["request_id"] == "req-stt-123"


def test_stt_endpoint_rejects_empty_and_unsupported_audio() -> None:
    """Verify empty audio or non-audio file returns 422."""
    with _make_client(provider=_MockSuccessSTTProvider()) as client:
        r_empty = client.post(
            "/api/v1/voice/stt",
            files={"file": ("empty.wav", b"", "audio/wav")},
            data={"language": "en"},
        )
        r_bad_type = client.post(
            "/api/v1/voice/stt",
            files={"file": ("notes.txt", b"hello", "text/plain")},
            data={"language": "en"},
        )

    assert r_empty.status_code == 422
    assert r_bad_type.status_code == 422


def test_stt_endpoint_rejects_oversized_audio() -> None:
    """Verify audio larger than STT_MAX_AUDIO_BYTES returns 413."""
    settings = Settings(_env_file=None, ENVIRONMENT="test", STT_MAX_AUDIO_BYTES=16)
    with _make_client(settings=settings, provider=_MockSuccessSTTProvider()) as client:
        response = client.post(
            "/api/v1/voice/stt",
            files={"file": ("large.wav", b"0" * 32, "audio/wav")},
            data={"language": "en"},
        )

    assert response.status_code == 413


def test_stt_endpoint_enforces_token_and_production_guard() -> None:
    """Verify token protection and production guard on /api/v1/voice/stt."""
    token_settings = Settings(_env_file=None, ENVIRONMENT="test", TTS_API_TOKEN="voice-secret")
    with _make_client(settings=token_settings, provider=_MockSuccessSTTProvider()) as client:
        unauth = client.post(
            "/api/v1/voice/stt",
            files={"file": ("a.wav", b"RIFF", "audio/wav")},
        )
        ok = client.post(
            "/api/v1/voice/stt",
            files={"file": ("a.wav", b"RIFF", "audio/wav")},
            headers={"X-API-Key": "voice-secret"},
        )
    assert unauth.status_code == 401
    assert ok.status_code == 200

    prod_settings = Settings(_env_file=None, ENVIRONMENT="production", TTS_API_TOKEN=None)
    with _make_client(settings=prod_settings, provider=_MockSuccessSTTProvider()) as client:
        blocked = client.post(
            "/api/v1/voice/stt",
            files={"file": ("a.wav", b"RIFF", "audio/wav")},
        )
    assert blocked.status_code == 403


def test_stt_endpoint_maps_provider_errors_cleanly() -> None:
    """Verify STT provider exceptions map to clean HTTP status codes."""
    cases = [
        (STTAuthenticationError(), 502),
        (STTRateLimitError(), 429),
        (STTTimeoutError(), 504),
        (STTUnavailableError(), 502),
    ]
    for exc, expected_status in cases:
        class _FailingSTTProvider:
            def __init__(self, error: Exception) -> None:
                self._error = error

            async def transcribe(self, *args, **kwargs) -> STTResult:
                raise self._error

            async def health_check(self) -> bool:
                return False

        with _make_client(provider=_FailingSTTProvider(exc)) as client:
            response = client.post(
                "/api/v1/voice/stt",
                files={"file": ("a.wav", b"RIFF", "audio/wav")},
            )
            assert response.status_code == expected_status
            assert "detail" in response.json()

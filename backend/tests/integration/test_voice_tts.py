"""Integration tests for POST /api/v1/voice/tts."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_tts_service
from app.core.config import Settings
from app.core.exceptions import (
    TTSAuthenticationError,
    TTSRateLimitError,
    TTSTimeoutError,
    TTSUnavailableError,
)
from app.main import create_application
from app.services.tts_service import TTSService
from app.voice.tts_base import TTSResult


class _MockSuccessProvider:
    async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
        return TTSResult(
            audio_bytes=b"mock-audio-stream",
            content_type="audio/mpeg",
            audio_format="mp3",
            sample_rate=44100,
            provider="fish_audio",
            model="s2.1-pro",
            voice_id=None,
            language=language,
            text_length=len(text),
            latency_ms=12.5,
        )


def _make_client(
    settings: Settings | None = None,
    provider=None,
) -> TestClient:
    resolved_settings = settings or Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=resolved_settings)
    if provider is not None:
        app.dependency_overrides[get_tts_service] = lambda: TTSService(
            provider=provider,
            settings=resolved_settings,
        )
    return TestClient(app)


def test_tts_endpoint_returns_audio_and_headers() -> None:
    """Verify POST /api/v1/voice/tts returns audio bytes, content-type, and metadata headers."""
    with _make_client(provider=_MockSuccessProvider()) as client:
        response = client.post(
            "/api/v1/voice/tts",
            json={
                "text": "Vanakkam! Enga clinic-ku welcome. Ungalukku eppadi help pannalaam?",
                "language": "ta-en",
            },
        )

    assert response.status_code == 200
    assert response.content == b"mock-audio-stream"
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["x-tts-provider"] == "fish_audio"
    assert response.headers["x-tts-model"] == "s2.1-pro"
    assert response.headers["x-tts-format"] == "mp3"
    assert response.headers["x-tts-sample-rate"] == "44100"
    assert response.headers["x-tts-language"] == "ta-en"


def test_tts_endpoint_rejects_empty_text() -> None:
    """Verify empty or whitespace-only text returns 422."""
    with _make_client(provider=_MockSuccessProvider()) as client:
        r_empty = client.post("/api/v1/voice/tts", json={"text": "", "language": "en"})
        r_spaces = client.post("/api/v1/voice/tts", json={"text": "   ", "language": "en"})

    assert r_empty.status_code == 422
    assert r_spaces.status_code == 422


def test_tts_endpoint_enforces_api_token_when_configured() -> None:
    """Verify X-API-Key / Bearer token authentication when TTS_API_TOKEN is set."""
    settings = Settings(_env_file=None, ENVIRONMENT="test", TTS_API_TOKEN="secret-tts-token")
    with _make_client(settings=settings, provider=_MockSuccessProvider()) as client:
        unauth = client.post("/api/v1/voice/tts", json={"text": "Hello", "language": "en"})
        wrong = client.post(
            "/api/v1/voice/tts",
            json={"text": "Hello", "language": "en"},
            headers={"X-API-Key": "wrong"},
        )
        ok_key = client.post(
            "/api/v1/voice/tts",
            json={"text": "Hello", "language": "en"},
            headers={"X-API-Key": "secret-tts-token"},
        )
        ok_bearer = client.post(
            "/api/v1/voice/tts",
            json={"text": "Hello", "language": "en"},
            headers={"Authorization": "Bearer secret-tts-token"},
        )

    assert unauth.status_code == 401
    assert wrong.status_code == 401
    assert ok_key.status_code == 200
    assert ok_bearer.status_code == 200


def test_tts_endpoint_blocks_public_access_without_token_in_production() -> None:
    """Verify TTS endpoint is blocked in production if TTS_API_TOKEN is not configured."""
    settings = Settings(_env_file=None, ENVIRONMENT="production", TTS_API_TOKEN=None)
    with _make_client(settings=settings, provider=_MockSuccessProvider()) as client:
        response = client.post("/api/v1/voice/tts", json={"text": "Hello", "language": "en"})

    assert response.status_code == 403


def test_tts_endpoint_enforces_rate_limit() -> None:
    """Verify rate limiting returns 429 with Retry-After header."""
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="test",
        TTS_RATE_LIMIT_REQUESTS=2,
        TTS_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    with _make_client(settings=settings, provider=_MockSuccessProvider()) as client:
        r1 = client.post("/api/v1/voice/tts", json={"text": "One", "language": "en"})
        r2 = client.post("/api/v1/voice/tts", json={"text": "Two", "language": "en"})
        r3 = client.post("/api/v1/voice/tts", json={"text": "Three", "language": "en"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "retry-after" in r3.headers


def test_tts_endpoint_maps_provider_errors_cleanly() -> None:
    """Verify provider exceptions map to appropriate HTTP status codes."""
    cases = [
        (TTSAuthenticationError(), 502),
        (TTSRateLimitError(), 429),
        (TTSTimeoutError(), 504),
        (TTSUnavailableError(), 502),
    ]
    for exc, expected_status in cases:
        class _FailingProvider:
            def __init__(self, error: Exception) -> None:
                self._error = error

            async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
                raise self._error

        with _make_client(provider=_FailingProvider(exc)) as client:
            response = client.post("/api/v1/voice/tts", json={"text": "Hello", "language": "en"})
            assert response.status_code == expected_status
            assert "detail" in response.json()

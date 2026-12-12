"""Unit tests for SarvamSTTClient and SarvamRealtimeSTTConfig."""

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    STTAuthenticationError,
    STTRateLimitError,
    STTTimeoutError,
    STTUnavailableError,
)
from app.integrations.stt.sarvam_client import SarvamSTTClient
from app.integrations.stt.sarvam_streaming import SarvamRealtimeSTTConfig


def _make_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "SARVAM_API_KEY": "test-sarvam-secret-key",
        "SARVAM_STT_MODEL": "saaras:v4",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.anyio
async def test_missing_sarvam_key_raises_configuration_error() -> None:
    """Verify missing SARVAM_API_KEY raises ConfigurationError."""
    client = SarvamSTTClient(settings=_make_settings(SARVAM_API_KEY=None))
    assert await client.health_check() is False

    with pytest.raises(ConfigurationError, match="SARVAM_API_KEY"):
        await client.transcribe(
            b"RIFF-fake-wav",
            filename="sample.wav",
            content_type="audio/wav",
            language_code="ta-IN",
            mode="transcribe",
        )


@pytest.mark.anyio
async def test_transcribe_success_sends_official_request_and_normalizes_response() -> None:
    """Verify Sarvam POST /speech-to-text request format and normalized STTResult."""
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("api-subscription-key")
        captured["content_type"] = request.headers.get("content-type", "")
        return httpx.Response(
            200,
            json={
                "request_id": "sarvam-req-001",
                "transcript": "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம்.",
                "language_code": "ta-IN",
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = SarvamSTTClient(settings=_make_settings(), http_client=http_client)
        assert await client.health_check() is True
        result = await client.transcribe(
            b"RIFF-fake-wav",
            filename="greeting.wav",
            content_type="audio/wav",
            language_code="ta-IN",
            mode="transcribe",
        )

    assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
    assert captured["key"] == "test-sarvam-secret-key"
    assert "multipart/form-data" in captured["content_type"]
    assert result.text == "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம்."
    assert result.language_code == "ta-IN"
    assert result.provider == "sarvam"
    assert result.model == "saaras:v4"
    assert result.mode == "transcribe"
    assert result.request_id == "sarvam-req-001"


@pytest.mark.anyio
async def test_sarvam_auth_failure_does_not_leak_key() -> None:
    """Verify 401 maps to STTAuthenticationError without leaking SARVAM_API_KEY."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": "Invalid key"}))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = SarvamSTTClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(STTAuthenticationError) as exc_info:
            await client.transcribe(
                b"RIFF-wav",
                filename="a.wav",
                content_type="audio/wav",
            )

    assert "test-sarvam-secret-key" not in exc_info.value.message


@pytest.mark.anyio
async def test_sarvam_rate_limit_raises_stt_rate_limit_error() -> None:
    """Verify 429 maps to STTRateLimitError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(429))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = SarvamSTTClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(STTRateLimitError):
            await client.transcribe(b"RIFF-wav", filename="a.wav", content_type="audio/wav")


@pytest.mark.anyio
async def test_sarvam_validation_error_raises_input_validation_error() -> None:
    """Verify 400 maps to InputValidationError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(400))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = SarvamSTTClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(InputValidationError):
            await client.transcribe(b"RIFF-wav", filename="a.wav", content_type="audio/wav")


@pytest.mark.anyio
async def test_sarvam_503_and_invalid_json_raise_stt_unavailable_error() -> None:
    """Verify 503, non-JSON, and missing transcript map to STTUnavailableError."""
    for resp in (
        httpx.Response(503),
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json={"request_id": "123"}),
    ):
        transport = httpx.MockTransport(lambda _req, r=resp: r)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = SarvamSTTClient(settings=_make_settings(), http_client=http_client)
            with pytest.raises(STTUnavailableError):
                await client.transcribe(b"RIFF-wav", filename="a.wav", content_type="audio/wav")


@pytest.mark.anyio
async def test_sarvam_timeout_and_network_error() -> None:
    """Verify ReadTimeout and ConnectError map to STTTimeoutError and STTUnavailableError."""
    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    def raise_connect(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connect error", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(raise_timeout)) as c1:
        client = SarvamSTTClient(settings=_make_settings(), http_client=c1)
        with pytest.raises(STTTimeoutError):
            await client.transcribe(b"RIFF-wav", filename="a.wav", content_type="audio/wav")

    async with httpx.AsyncClient(transport=httpx.MockTransport(raise_connect)) as c2:
        client = SarvamSTTClient(settings=_make_settings(), http_client=c2)
        with pytest.raises(STTUnavailableError):
            await client.transcribe(b"RIFF-wav", filename="a.wav", content_type="audio/wav")


def test_sarvam_realtime_ws_config() -> None:
    """Verify isolated realtime streaming WebSocket URL and headers."""
    cfg = SarvamRealtimeSTTConfig(settings=_make_settings())
    url = cfg.build_ws_url(language_code="ta-IN", mode="codemix", sample_rate=16000)
    assert url.startswith("wss://api.sarvam.ai/speech-to-text-realtime/ws?")
    assert "model=saaras%3Av4" in url
    assert "mode=codemix" in url
    assert cfg.build_headers() == {"api-subscription-key": "test-sarvam-secret-key"}

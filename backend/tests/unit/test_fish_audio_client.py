"""Unit tests for FishAudioTTSClient using mocked HTTP transport."""

import json

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    TTSAuthenticationError,
    TTSRateLimitError,
    TTSTimeoutError,
    TTSUnavailableError,
)
from app.integrations.fish_audio.client import FishAudioTTSClient


def _make_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "FISH_AUDIO_API_KEY": "test-fish-secret-key",
        "FISH_AUDIO_MODEL": "s2.1-pro",
        "FISH_AUDIO_VOICE_ID": "9a9cf47702da476aa4629e2506d4a857",
        "FISH_AUDIO_OUTPUT_FORMAT": "mp3",
        "FISH_AUDIO_SAMPLE_RATE": 44100,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.anyio
async def test_missing_api_key_raises_configuration_error() -> None:
    """Verify missing FISH_AUDIO_API_KEY fails with ConfigurationError."""
    settings = _make_settings(FISH_AUDIO_API_KEY=None)
    client = FishAudioTTSClient(settings=settings)

    with pytest.raises(ConfigurationError, match="FISH_AUDIO_API_KEY"):
        await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_synthesize_success_sends_official_request_and_returns_audio() -> None:
    """Verify request headers/payload match Fish Audio API and return TTSResult."""
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["model"] = request.headers.get("model")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, content=b"ID3-fake-mp3-bytes")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        result = await client.synthesize(
            "Vanakkam! Enga clinic-ku welcome.",
            language="ta-en",
        )

    assert captured["url"] == "https://api.fish.audio/v1/tts"
    assert captured["auth"] == "Bearer test-fish-secret-key"
    assert captured["model"] == "s2.1-pro"
    assert captured["body"] == {
        "text": "Vanakkam! Enga clinic-ku welcome.",
        "format": "mp3",
        "sample_rate": 44100,
        "reference_id": "9a9cf47702da476aa4629e2506d4a857",
    }
    assert result.audio_bytes == b"ID3-fake-mp3-bytes"
    assert result.content_type == "audio/mpeg"
    assert result.audio_format == "mp3"
    assert result.sample_rate == 44100
    assert result.provider == "fish_audio"
    assert result.language == "ta-en"


@pytest.mark.anyio
async def test_authentication_failure_does_not_leak_api_key() -> None:
    """Verify 401 maps to TTSAuthenticationError without exposing the key."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": "Unauthorized"}))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSAuthenticationError) as exc_info:
            await client.synthesize("Hello", language="en")

    assert "test-fish-secret-key" not in exc_info.value.message


@pytest.mark.anyio
async def test_rate_limit_response_raises_tts_rate_limit_error() -> None:
    """Verify 429 maps to TTSRateLimitError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(429, json={"error": "Too many requests"}))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSRateLimitError):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_provider_validation_error_raises_input_validation_error() -> None:
    """Verify 400/422 maps to InputValidationError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(400, json={"error": "Bad request"}))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(InputValidationError):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_provider_503_raises_tts_unavailable_error() -> None:
    """Verify 5xx maps to TTSUnavailableError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(503, text="Service Unavailable"))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSUnavailableError):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_network_timeout_raises_tts_timeout_error() -> None:
    """Verify httpx.ReadTimeout maps to TTSTimeoutError."""
    def raise_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    transport = httpx.MockTransport(raise_timeout)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSTimeoutError):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_network_error_raises_tts_unavailable_error() -> None:
    """Verify httpx.ConnectError maps to TTSUnavailableError."""
    def raise_connect_error(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection failed", request=request)

    transport = httpx.MockTransport(raise_connect_error)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSUnavailableError):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_empty_audio_response_raises_tts_unavailable_error() -> None:
    """Verify 200 OK with empty audio body maps to TTSUnavailableError."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, content=b""))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = FishAudioTTSClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(TTSUnavailableError, match="empty audio"):
            await client.synthesize("Hello", language="en")


@pytest.mark.anyio
async def test_fish_audio_health_check() -> None:
    """Verify FishAudioTTSClient.health_check reflects API key presence."""
    configured = FishAudioTTSClient(settings=_make_settings())
    unconfigured = FishAudioTTSClient(settings=_make_settings(FISH_AUDIO_API_KEY=None))
    assert await configured.health_check() is True
    assert await unconfigured.health_check() is False

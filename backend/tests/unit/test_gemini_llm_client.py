"""Unit tests for GeminiLLMClient using mocked HTTP transport."""

import json

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    LLMAuthenticationError,
    LLMMalformedResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.integrations.llm.base import LLMMessage, LLMToolDefinition
from app.integrations.llm.gemini_client import GeminiLLMClient


def _make_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "LLM_API_KEY": "test-gemini-secret-key",
        "LLM_MODEL": "gemini-2.5-flash",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.anyio
async def test_missing_llm_key_raises_configuration_error() -> None:
    """Verify missing LLM_API_KEY fails with ConfigurationError."""
    client = GeminiLLMClient(settings=_make_settings(LLM_API_KEY=None))
    assert await client.health_check() is False

    with pytest.raises(ConfigurationError, match="LLM_API_KEY"):
        await client.generate([LLMMessage(role="user", content="Hi")], system_prompt="Be helpful")


@pytest.mark.anyio
async def test_gemini_generate_success_and_tool_call_parsing() -> None:
    """Verify official generateContent request format and normalized LLMResponse."""
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["key"] = request.headers.get("x-goog-api-key")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Vanakkam! How can I help you today?"},
                                {
                                    "functionCall": {
                                        "name": "check_receptionist_capabilities",
                                        "args": {"topic": "languages"},
                                    }
                                },
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 50,
                    "candidatesTokenCount": 12,
                    "totalTokenCount": 62,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = GeminiLLMClient(settings=_make_settings(), http_client=http_client)
        assert await client.health_check() is True
        res = await client.generate(
            [LLMMessage(role="user", content="Vanakkam!")],
            system_prompt="You are a clinic receptionist.",
            tools=[
                LLMToolDefinition(
                    name="check_receptionist_capabilities",
                    description="Check capabilities",
                    parameters_schema={"type": "object", "properties": {"topic": {"type": "string"}}},
                )
            ],
        )

    assert captured["url"] == "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
    assert captured["key"] == "test-gemini-secret-key"
    assert captured["body"]["system_instruction"]["parts"][0]["text"] == "You are a clinic receptionist."
    assert res.text == "Vanakkam! How can I help you today?"
    assert len(res.tool_calls) == 1
    assert res.tool_calls[0].name == "check_receptionist_capabilities"
    assert res.tool_calls[0].arguments == {"topic": "languages"}
    assert res.usage["totalTokenCount"] == 62


@pytest.mark.anyio
async def test_gemini_auth_failure_does_not_leak_key() -> None:
    """Verify 401/403 maps to LLMAuthenticationError without leaking LLM_API_KEY."""
    transport = httpx.MockTransport(lambda _req: httpx.Response(401, json={"error": "bad key"}))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = GeminiLLMClient(settings=_make_settings(), http_client=http_client)
        with pytest.raises(LLMAuthenticationError) as exc_info:
            await client.generate([LLMMessage(role="user", content="Hi")], system_prompt="Test")

    assert "test-gemini-secret-key" not in exc_info.value.message


@pytest.mark.anyio
async def test_gemini_rate_limit_timeout_and_unavailable() -> None:
    """Verify 429, ReadTimeout, and 503 map to appropriate LLM exceptions."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(429))) as c1:
        with pytest.raises(LLMRateLimitError):
            await GeminiLLMClient(_make_settings(), http_client=c1).generate(
                [LLMMessage(role="user", content="Hi")], system_prompt="Test"
            )

    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(raise_timeout)) as c2:
        with pytest.raises(LLMTimeoutError):
            await GeminiLLMClient(_make_settings(), http_client=c2).generate(
                [LLMMessage(role="user", content="Hi")], system_prompt="Test"
            )

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(503))) as c3:
        with pytest.raises(LLMUnavailableError):
            await GeminiLLMClient(_make_settings(), http_client=c3).generate(
                [LLMMessage(role="user", content="Hi")], system_prompt="Test"
            )


@pytest.mark.anyio
async def test_gemini_malformed_responses_raise_error() -> None:
    """Verify non-JSON, missing candidates, or empty content raise LLMMalformedResponseError."""
    bad_payloads = [
        httpx.Response(200, text="not-json"),
        httpx.Response(200, json={"candidates": []}),
        httpx.Response(200, json={"candidates": [{"content": {"parts": []}}]}),
    ]
    for resp in bad_payloads:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r, r=resp: r)) as client:
            with pytest.raises(LLMMalformedResponseError):
                await GeminiLLMClient(_make_settings(), http_client=client).generate(
                    [LLMMessage(role="user", content="Hi")], system_prompt="Test"
                )

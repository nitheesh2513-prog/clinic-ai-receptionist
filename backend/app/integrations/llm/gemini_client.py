"""Google Gemini REST API adapter implementing LLMProvider."""

import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    LLMAuthenticationError,
    LLMMalformedResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.core.logging import get_logger
from app.integrations.llm.base import (
    LLMMessage,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
)


class GeminiLLMClient:
    """Async adapter for Google Gemini generateContent REST API."""

    provider_name = "gemini"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._logger = get_logger("app.integrations.llm.gemini")

    def _build_headers(self) -> dict[str, str]:
        if not self._settings.LLM_API_KEY:
            raise ConfigurationError(
                "LLM_API_KEY is not configured. Set it in your environment or .env file."
            )
        api_key = self._settings.LLM_API_KEY.get_secret_value().strip()
        if not api_key:
            raise ConfigurationError("LLM_API_KEY cannot be empty.")

        return {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }

    def _build_payload(
        self,
        messages: list[LLMMessage],
        *,
        system_prompt: str,
        tools: list[LLMToolDefinition] | None = None,
    ) -> dict[str, Any]:
        contents: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role == "assistant":
                contents.append({"role": "model", "parts": [{"text": msg.content}]})
            elif msg.role == "tool":
                contents.append(
                    {
                        "role": "user",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": msg.tool_name or "tool",
                                    "response": {"result": msg.content},
                                }
                            }
                        ],
                    }
                )
            else:
                contents.append({"role": "user", "parts": [{"text": msg.content}]})

        payload: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": self._settings.LLM_TEMPERATURE,
                "maxOutputTokens": self._settings.LLM_MAX_OUTPUT_TOKENS,
            },
        }

        if tools:
            payload["tools"] = [
                {
                    "function_declarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters_schema,
                        }
                        for t in tools
                    ]
                }
            ]

        return payload

    def _handle_error_response(self, response: httpx.Response) -> None:
        status = response.status_code
        if status in (401, 403):
            self._logger.warning("Gemini authentication failed (status=%d)", status)
            raise LLMAuthenticationError("LLM provider authentication failed. Verify LLM_API_KEY.")
        if status == 429:
            self._logger.warning("Gemini rate limit exceeded (status=429)")
            raise LLMRateLimitError("LLM provider rate limit exceeded. Please retry shortly.")
        if status in (400, 422):
            self._logger.warning("Gemini rejected request payload (status=%d)", status)
            raise InputValidationError(f"LLM provider rejected request parameters (status {status}).")
        if status >= 500:
            self._logger.error("Gemini server error (status=%d)", status)
            raise LLMUnavailableError(f"LLM provider error (status {status}).")

        self._logger.error("Unexpected Gemini response (status=%d)", status)
        raise LLMUnavailableError(f"Unexpected LLM provider response (status {status}).")

    def _parse_response(self, payload: Any, latency_ms: float) -> LLMResponse:
        if not isinstance(payload, dict):
            raise LLMMalformedResponseError("LLM response body is not a JSON object.")

        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise LLMMalformedResponseError("LLM response missing candidates.")

        first = candidates[0]
        if not isinstance(first, dict):
            raise LLMMalformedResponseError("LLM candidate entry is invalid.")

        content = first.get("content")
        if not isinstance(content, dict) or not isinstance(content.get("parts"), list):
            raise LLMMalformedResponseError("LLM candidate missing content parts.")

        text_parts: list[str] = []
        tool_calls: list[LLMToolCall] = []

        for part in content["parts"]:
            if not isinstance(part, dict):
                continue
            if isinstance(part.get("text"), str):
                text_parts.append(part["text"])
            if isinstance(part.get("functionCall"), dict):
                fc = part["functionCall"]
                name = fc.get("name")
                args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
                if isinstance(name, str) and name.strip():
                    tool_calls.append(LLMToolCall(name=name.strip(), arguments=args))

        combined_text = "\n".join(p.strip() for p in text_parts if p.strip()).strip()
        if not combined_text and not tool_calls:
            raise LLMMalformedResponseError("LLM candidate contained neither text nor tool calls.")

        usage_raw = payload.get("usageMetadata") if isinstance(payload.get("usageMetadata"), dict) else {}
        usage: dict[str, int] = {}
        for key in ("promptTokenCount", "candidatesTokenCount", "totalTokenCount"):
            val = usage_raw.get(key)
            if isinstance(val, int):
                usage[key] = val

        finish_reason = first.get("finishReason") if isinstance(first.get("finishReason"), str) else None

        return LLMResponse(
            text=combined_text,
            provider=self.provider_name,
            model=self._settings.LLM_MODEL,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=latency_ms,
        )

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        system_prompt: str,
        tools: list[LLMToolDefinition] | None = None,
    ) -> LLMResponse:
        """Send conversation messages to Gemini generateContent and return normalized LLMResponse."""
        headers = self._build_headers()
        payload = self._build_payload(messages, system_prompt=system_prompt, tools=tools)
        base = self._settings.LLM_BASE_URL.rstrip("/")
        url = f"{base}/models/{self._settings.LLM_MODEL}:generateContent"

        start = time.perf_counter()
        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self._settings.LLM_TIMEOUT_SECONDS,
                )
            else:
                async with httpx.AsyncClient(timeout=self._settings.LLM_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            self._logger.error(
                "Gemini request timed out after %.1fs",
                self._settings.LLM_TIMEOUT_SECONDS,
            )
            raise LLMTimeoutError("LLM request timed out.") from exc
        except httpx.RequestError as exc:
            self._logger.error("Gemini network error: %s", exc.__class__.__name__)
            raise LLMUnavailableError("Unable to reach LLM provider.") from exc

        if response.status_code != 200:
            self._handle_error_response(response)

        try:
            raw_json = response.json()
        except ValueError as exc:
            self._logger.error("Gemini returned non-JSON response")
            raise LLMMalformedResponseError("LLM provider returned invalid JSON.") from exc

        latency_ms = (time.perf_counter() - start) * 1000
        result = self._parse_response(raw_json, latency_ms)
        self._logger.info(
            "Gemini generated response (model=%s, msgs=%d, tool_calls=%d, latency_ms=%.1f)",
            self._settings.LLM_MODEL,
            len(messages),
            len(result.tool_calls),
            latency_ms,
        )
        return result

    async def health_check(self) -> bool:
        """Verify Gemini configuration is present without making a billable call."""
        return bool(
            self._settings.LLM_API_KEY
            and self._settings.LLM_API_KEY.get_secret_value().strip()
            and self._settings.LLM_MODEL
            and self._settings.LLM_BASE_URL
        )

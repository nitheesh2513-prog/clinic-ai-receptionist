"""Sarvam AI Saaras v4 Speech-to-Text REST client."""

import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    STTAuthenticationError,
    STTRateLimitError,
    STTTimeoutError,
    STTUnavailableError,
)
from app.core.logging import get_logger
from app.voice.stt_base import STTResult


class SarvamSTTClient:
    """Async REST client for Sarvam AI POST /speech-to-text (Saaras v4)."""

    provider_name = "sarvam"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._logger = get_logger("app.integrations.stt.sarvam")

    def _build_headers(self) -> dict[str, str]:
        if not self._settings.SARVAM_API_KEY:
            raise ConfigurationError(
                "SARVAM_API_KEY is not configured. Set it in your environment or .env file."
            )
        api_key = self._settings.SARVAM_API_KEY.get_secret_value().strip()
        if not api_key:
            raise ConfigurationError("SARVAM_API_KEY cannot be empty.")

        return {"api-subscription-key": api_key}

    def _handle_error_response(self, response: httpx.Response) -> None:
        status = response.status_code
        if status in (401, 403):
            self._logger.warning("Sarvam STT authentication failed (status=%d)", status)
            raise STTAuthenticationError("Sarvam STT authentication failed. Verify SARVAM_API_KEY.")
        if status == 429:
            self._logger.warning("Sarvam STT rate limit exceeded (status=429)")
            raise STTRateLimitError("Sarvam STT rate limit exceeded. Please retry shortly.")
        if status in (400, 422):
            self._logger.warning("Sarvam STT rejected audio input (status=%d)", status)
            raise InputValidationError(f"Sarvam STT rejected audio parameters (status {status}).")
        if status >= 500:
            self._logger.error("Sarvam STT server error (status=%d)", status)
            raise STTUnavailableError(f"Sarvam STT service error (status {status}).")

        self._logger.error("Unexpected Sarvam STT response (status=%d)", status)
        raise STTUnavailableError(f"Unexpected Sarvam STT response (status {status}).")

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
        """Transcribe audio bytes via Sarvam POST /speech-to-text."""
        headers = self._build_headers()
        url = f"{self._settings.SARVAM_BASE_URL.rstrip('/')}/speech-to-text"

        data: dict[str, str] = {
            "model": self._settings.SARVAM_STT_MODEL,
            "mode": mode,
        }
        if language_code:
            data["language_code"] = language_code
        if prompt:
            data["prompt"] = prompt

        files = {"file": (filename, audio_bytes, content_type)}

        start = time.perf_counter()
        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    url,
                    headers=headers,
                    data=data,
                    files=files,
                    timeout=self._settings.SARVAM_STT_TIMEOUT_SECONDS,
                )
            else:
                async with httpx.AsyncClient(timeout=self._settings.SARVAM_STT_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, headers=headers, data=data, files=files)
        except httpx.TimeoutException as exc:
            self._logger.error(
                "Sarvam STT request timed out after %.1fs",
                self._settings.SARVAM_STT_TIMEOUT_SECONDS,
            )
            raise STTTimeoutError("Sarvam STT request timed out.") from exc
        except httpx.RequestError as exc:
            self._logger.error("Sarvam STT network error: %s", exc.__class__.__name__)
            raise STTUnavailableError("Unable to reach Sarvam STT service.") from exc

        if response.status_code != 200:
            self._handle_error_response(response)

        try:
            payload: Any = response.json()
        except ValueError as exc:
            self._logger.error("Sarvam STT returned non-JSON response")
            raise STTUnavailableError("Sarvam STT returned an invalid response format.") from exc

        if not isinstance(payload, dict) or "transcript" not in payload or not isinstance(payload["transcript"], str):
            self._logger.error("Sarvam STT response missing 'transcript' field")
            raise STTUnavailableError("Sarvam STT response missing expected transcript.")

        latency_ms = (time.perf_counter() - start) * 1000
        words = payload.get("words") if isinstance(payload.get("words"), list) else []
        detected_language = payload.get("language_code") if isinstance(payload.get("language_code"), str) else language_code
        request_id = payload.get("request_id") if isinstance(payload.get("request_id"), str) else None

        self._logger.info(
            "Sarvam STT transcribed (lang=%s, mode=%s, bytes=%d, latency_ms=%.1f, req_id=%s)",
            detected_language or "auto",
            mode,
            len(audio_bytes),
            latency_ms,
            request_id or "none",
        )

        return STTResult(
            text=payload["transcript"],
            language_code=detected_language,
            provider=self.provider_name,
            model=self._settings.SARVAM_STT_MODEL,
            mode=mode,
            request_id=request_id,
            words=words,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> bool:
        """Verify Sarvam STT configuration is present without making a billable call."""
        return bool(
            self._settings.SARVAM_API_KEY
            and self._settings.SARVAM_API_KEY.get_secret_value().strip()
            and self._settings.SARVAM_BASE_URL
        )

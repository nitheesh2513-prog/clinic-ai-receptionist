"""Fish Audio Text-to-Speech API integration client."""

import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    TTSAuthenticationError,
    TTSRateLimitError,
    TTSTimeoutError,
    TTSUnavailableError,
)
from app.core.logging import get_logger
from app.voice.tts_base import TTSResult

_CONTENT_TYPES: dict[str, str] = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
    "opus": "audio/opus",
}


class FishAudioTTSClient:
    """Async client for Fish Audio POST /v1/tts endpoint."""

    provider_name = "fish_audio"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._logger = get_logger("app.integrations.fish_audio")

    def _build_headers(self) -> dict[str, str]:
        if not self._settings.FISH_AUDIO_API_KEY:
            raise ConfigurationError(
                "FISH_AUDIO_API_KEY is not configured. Set it in your environment or .env file."
            )
        api_key = self._settings.FISH_AUDIO_API_KEY.get_secret_value().strip()
        if not api_key:
            raise ConfigurationError("FISH_AUDIO_API_KEY cannot be empty.")

        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "model": self._settings.FISH_AUDIO_MODEL,
        }

    def _build_payload(
        self,
        text: str,
        *,
        output_format: str | None = None,
        sample_rate: int | None = None,
    ) -> dict[str, Any]:
        resolved_format = output_format or self._settings.FISH_AUDIO_OUTPUT_FORMAT
        resolved_rate = sample_rate or self._settings.FISH_AUDIO_SAMPLE_RATE
        payload: dict[str, Any] = {
            "text": text,
            "format": resolved_format,
            "sample_rate": resolved_rate,
        }
        if self._settings.FISH_AUDIO_VOICE_ID:
            payload["reference_id"] = self._settings.FISH_AUDIO_VOICE_ID
        return payload

    def _handle_error_response(self, response: httpx.Response) -> None:
        status = response.status_code
        if status in (401, 403):
            self._logger.warning("Fish Audio authentication failed (status=%d)", status)
            raise TTSAuthenticationError("Fish Audio authentication failed. Verify FISH_AUDIO_API_KEY.")
        if status == 429:
            self._logger.warning("Fish Audio rate limit exceeded (status=429)")
            raise TTSRateLimitError("Fish Audio rate limit exceeded. Please retry shortly.")
        if status in (400, 422):
            self._logger.warning("Fish Audio rejected request input (status=%d)", status)
            raise InputValidationError(f"Fish Audio rejected TTS parameters (status {status}).")
        if status >= 500:
            self._logger.error("Fish Audio server error (status=%d)", status)
            raise TTSUnavailableError(f"Fish Audio service error (status {status}).")

        self._logger.error("Unexpected Fish Audio response (status=%d)", status)
        raise TTSUnavailableError(f"Unexpected Fish Audio response (status {status}).")

    async def synthesize(
        self,
        text: str,
        language: str = "ta-en",
        *,
        output_format: str | None = None,
        sample_rate: int | None = None,
    ) -> TTSResult:
        """Synthesize speech audio bytes using Fish Audio POST /v1/tts."""
        headers = self._build_headers()
        audio_format = output_format or self._settings.FISH_AUDIO_OUTPUT_FORMAT
        resolved_rate = sample_rate or self._settings.FISH_AUDIO_SAMPLE_RATE
        payload = self._build_payload(
            text,
            output_format=audio_format,
            sample_rate=resolved_rate,
        )
        url = f"{self._settings.FISH_AUDIO_BASE_URL.rstrip('/')}/v1/tts"

        start = time.perf_counter()
        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=self._settings.FISH_AUDIO_TIMEOUT_SECONDS,
                )
            else:
                async with httpx.AsyncClient(timeout=self._settings.FISH_AUDIO_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            self._logger.error("Fish Audio request timed out after %.1fs", self._settings.FISH_AUDIO_TIMEOUT_SECONDS)
            raise TTSTimeoutError("Fish Audio TTS request timed out.") from exc
        except httpx.RequestError as exc:
            self._logger.error("Fish Audio network error: %s", exc.__class__.__name__)
            raise TTSUnavailableError("Unable to reach Fish Audio TTS service.") from exc

        if response.status_code != 200:
            self._handle_error_response(response)

        audio_bytes = response.content
        if not audio_bytes:
            self._logger.error("Fish Audio returned an empty audio payload")
            raise TTSUnavailableError("Fish Audio returned empty audio data.")

        latency_ms = (time.perf_counter() - start) * 1000
        content_type = _CONTENT_TYPES.get(audio_format, "application/octet-stream")

        self._logger.info(
            "Fish Audio TTS synthesized (lang=%s, chars=%d, format=%s, bytes=%d, latency_ms=%.1f)",
            language,
            len(text),
            audio_format,
            len(audio_bytes),
            latency_ms,
        )

        return TTSResult(
            audio_bytes=audio_bytes,
            content_type=content_type,
            audio_format=audio_format,
            sample_rate=resolved_rate,
            provider=self.provider_name,
            model=self._settings.FISH_AUDIO_MODEL,
            voice_id=self._settings.FISH_AUDIO_VOICE_ID,
            language=language,
            text_length=len(text),
            latency_ms=latency_ms,
        )

    async def health_check(self) -> bool:
        """Verify Fish Audio configuration is present without making a billable call."""
        return bool(
            self._settings.FISH_AUDIO_API_KEY
            and self._settings.FISH_AUDIO_API_KEY.get_secret_value().strip()
            and self._settings.FISH_AUDIO_BASE_URL
        )

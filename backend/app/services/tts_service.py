"""Reusable Text-to-Speech application service."""

import inspect

from app.core.config import Settings
from app.core.exceptions import InputValidationError
from app.core.logging import get_logger
from app.voice.tts_base import TTSProvider, TTSResult

_MAX_TTS_TEXT_LENGTH = 2000


class TTSService:
    """Coordinates text validation and speech synthesis via an injected TTSProvider."""

    def __init__(self, provider: TTSProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings
        self._logger = get_logger("app.services.tts")

    async def synthesize_speech(
        self,
        text: str,
        language: str | None = None,
        *,
        output_format: str | None = None,
        sample_rate: int | None = None,
    ) -> TTSResult:
        """Validate input text and language, then synthesize speech audio."""
        cleaned_text = text.strip()
        if not cleaned_text:
            raise InputValidationError("TTS input text cannot be empty.")

        if len(cleaned_text) > _MAX_TTS_TEXT_LENGTH:
            raise InputValidationError(
                f"TTS input text exceeds maximum length of {_MAX_TTS_TEXT_LENGTH} characters."
            )

        resolved_language = language or self._settings.DEFAULT_LANGUAGE
        if resolved_language not in self._settings.SUPPORTED_LANGUAGES:
            supported = ", ".join(self._settings.SUPPORTED_LANGUAGES)
            raise InputValidationError(
                f"Unsupported language '{resolved_language}'. Supported: {supported}"
            )

        self._logger.debug(
            "Synthesizing speech (lang=%s, chars=%d)",
            resolved_language,
            len(cleaned_text),
        )
        kwargs: dict[str, object] = {}
        sig = inspect.signature(self._provider.synthesize)
        if output_format is not None and "output_format" in sig.parameters:
            kwargs["output_format"] = output_format
        if sample_rate is not None and "sample_rate" in sig.parameters:
            kwargs["sample_rate"] = sample_rate
        return await self._provider.synthesize(
            text=cleaned_text,
            language=resolved_language,
            **kwargs,
        )

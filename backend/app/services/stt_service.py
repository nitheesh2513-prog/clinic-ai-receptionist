"""Reusable Speech-to-Text application service."""

from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import InputValidationError
from app.core.logging import get_logger
from app.voice.stt_base import STTProvider, STTResult

SUPPORTED_AUDIO_EXTENSIONS: set[str] = {
    ".wav",
    ".mp3",
    ".aac",
    ".flac",
    ".ogg",
    ".opus",
    ".m4a",
    ".mp4",
    ".aiff",
    ".amr",
    ".wma",
    ".webm",
}

SUPPORTED_AUDIO_MIME_TYPES: set[str] = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/aac",
    "audio/flac",
    "audio/ogg",
    "audio/opus",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/aiff",
    "audio/amr",
    "audio/x-ms-wma",
    "audio/webm",
}

_LANGUAGE_MAP: dict[str, tuple[str, str]] = {
    "ta": ("ta-IN", "transcribe"),
    "en": ("en-IN", "transcribe"),
    "ta-en": ("ta-IN", "codemix"),
}


class STTService:
    """Coordinates audio validation and speech-to-text via an injected STTProvider."""

    def __init__(self, provider: STTProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings
        self._logger = get_logger("app.services.stt")

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        content_type: str | None = None,
        language: str | None = None,
        mode: str | None = None,
        prompt: str | None = None,
    ) -> STTResult:
        """Validate audio bytes, format, size, and language, then transcribe."""
        if not audio_bytes:
            raise InputValidationError("Audio file cannot be empty.")

        if len(audio_bytes) > self._settings.STT_MAX_AUDIO_BYTES:
            raise InputValidationError(
                f"Audio file exceeds maximum allowed size of {self._settings.STT_MAX_AUDIO_BYTES} bytes."
            )

        ext = Path(filename).suffix.lower()
        normalized_mime = (content_type or "").split(";")[0].strip().lower()

        if ext not in SUPPORTED_AUDIO_EXTENSIONS and normalized_mime not in SUPPORTED_AUDIO_MIME_TYPES:
            raise InputValidationError(
                "Unsupported audio format. Supported formats: WAV, MP3, AAC, FLAC, OGG/Opus, M4A/MP4, WebM."
            )

        resolved_language = language or self._settings.DEFAULT_LANGUAGE
        if resolved_language not in self._settings.SUPPORTED_LANGUAGES:
            supported = ", ".join(self._settings.SUPPORTED_LANGUAGES)
            raise InputValidationError(
                f"Unsupported language '{resolved_language}'. Supported: {supported}"
            )

        default_bcp47, default_mode = _LANGUAGE_MAP[resolved_language]
        resolved_mode = mode or default_mode
        resolved_content_type = normalized_mime or "audio/wav"

        self._logger.debug(
            "Transcribing audio (lang=%s, bcp47=%s, mode=%s, bytes=%d)",
            resolved_language,
            default_bcp47,
            resolved_mode,
            len(audio_bytes),
        )
        return await self._provider.transcribe(
            audio_bytes,
            filename=filename or "audio.wav",
            content_type=resolved_content_type,
            language_code=default_bcp47,
            mode=resolved_mode,
            prompt=prompt,
        )

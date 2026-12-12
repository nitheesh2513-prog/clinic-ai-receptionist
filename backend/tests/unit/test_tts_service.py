"""Unit tests for the provider-agnostic TTSService."""

import pytest

from app.core.config import Settings
from app.core.exceptions import InputValidationError
from app.services.tts_service import TTSService
from app.voice.tts_base import TTSResult


class _FakeTTSProvider:
    async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
        return TTSResult(
            audio_bytes=b"fake-audio",
            content_type="audio/mpeg",
            audio_format="mp3",
            sample_rate=44100,
            provider="fake",
            model="test-model",
            voice_id=None,
            language=language,
            text_length=len(text),
            latency_ms=1.0,
        )


@pytest.mark.anyio
async def test_empty_text_raises_input_validation_error() -> None:
    """Verify blank or whitespace-only text is rejected."""
    settings = Settings(_env_file=None)
    service = TTSService(provider=_FakeTTSProvider(), settings=settings)

    with pytest.raises(InputValidationError, match="cannot be empty"):
        await service.synthesize_speech("   ", language="en")


@pytest.mark.anyio
async def test_unsupported_language_raises_input_validation_error() -> None:
    """Verify unsupported language codes are rejected."""
    settings = Settings(_env_file=None)
    service = TTSService(provider=_FakeTTSProvider(), settings=settings)

    with pytest.raises(InputValidationError, match="Unsupported language"):
        await service.synthesize_speech("Hello", language="fr")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("language", "sentence"),
    [
        ("ta", "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம். உங்களுக்கு எப்படி உதவலாம்?"),
        ("ta-en", "Vanakkam! Enga clinic-ku welcome. Ungalukku eppadi help pannalaam?"),
        ("en", "Hello! Welcome to our clinic. How may I help you today?"),
    ],
)
async def test_multilingual_sentences_succeed(language: str, sentence: str) -> None:
    """Verify Tamil, Tanglish, and English clinic greetings synthesize cleanly."""
    settings = Settings(_env_file=None)
    service = TTSService(provider=_FakeTTSProvider(), settings=settings)

    result = await service.synthesize_speech(sentence, language=language)
    assert result.audio_bytes == b"fake-audio"
    assert result.language == language
    assert result.text_length == len(sentence)

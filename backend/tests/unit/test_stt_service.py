"""Unit tests for STTService and STT/TTS architectural independence."""

import pytest

from app.core.config import Settings
from app.core.exceptions import InputValidationError
from app.integrations.fish_audio.client import FishAudioTTSClient
from app.integrations.stt.sarvam_client import SarvamSTTClient
from app.services.stt_service import STTService
from app.services.tts_service import TTSService
from app.voice.stt_base import STTResult
from app.voice.tts_base import TTSResult


class _FakeSTTProvider:
    def __init__(self) -> None:
        self.calls: list[dict] = []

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
        self.calls.append(
            {
                "filename": filename,
                "content_type": content_type,
                "language_code": language_code,
                "mode": mode,
                "size": len(audio_bytes),
            }
        )
        sample_texts = {
            ("ta-IN", "transcribe"): "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம். உங்களுக்கு எப்படி உதவலாம்?",
            ("ta-IN", "codemix"): "Vanakkam! Enga clinic-ku welcome. Ungalukku eppadi help pannalaam?",
            ("en-IN", "transcribe"): "Hello! Welcome to our clinic. How may I help you today?",
        }
        return STTResult(
            text=sample_texts.get((language_code or "", mode), "ok"),
            language_code=language_code,
            provider="fake_stt",
            model="saaras:v4",
            mode=mode,
            request_id="req-fake-1",
            latency_ms=5.0,
        )

    async def health_check(self) -> bool:
        return True


@pytest.mark.anyio
async def test_empty_audio_raises_input_validation_error() -> None:
    """Verify empty audio payload is rejected."""
    service = STTService(provider=_FakeSTTProvider(), settings=Settings(_env_file=None))
    with pytest.raises(InputValidationError, match="cannot be empty"):
        await service.transcribe_audio(b"", filename="empty.wav", content_type="audio/wav")


@pytest.mark.anyio
async def test_oversized_audio_raises_input_validation_error() -> None:
    """Verify audio exceeding STT_MAX_AUDIO_BYTES is rejected."""
    settings = Settings(_env_file=None, STT_MAX_AUDIO_BYTES=10)
    service = STTService(provider=_FakeSTTProvider(), settings=settings)
    with pytest.raises(InputValidationError, match="exceeds maximum"):
        await service.transcribe_audio(b"0" * 11, filename="big.wav", content_type="audio/wav")


@pytest.mark.anyio
async def test_unsupported_audio_format_raises_input_validation_error() -> None:
    """Verify non-audio file extensions and MIME types are rejected."""
    service = STTService(provider=_FakeSTTProvider(), settings=Settings(_env_file=None))
    with pytest.raises(InputValidationError, match="Unsupported audio format"):
        await service.transcribe_audio(b"hello", filename="notes.txt", content_type="text/plain")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("language", "expected_bcp47", "expected_mode", "expected_text"),
    [
        ("ta", "ta-IN", "transcribe", "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம். உங்களுக்கு எப்படி உதவலாம்?"),
        ("ta-en", "ta-IN", "codemix", "Vanakkam! Enga clinic-ku welcome. Ungalukku eppadi help pannalaam?"),
        ("en", "en-IN", "transcribe", "Hello! Welcome to our clinic. How may I help you today?"),
    ],
)
async def test_multilingual_stt_mapping(
    language: str,
    expected_bcp47: str,
    expected_mode: str,
    expected_text: str,
) -> None:
    """Verify Tamil, Tanglish (codemix), and English map to expected Saaras v4 options."""
    provider = _FakeSTTProvider()
    service = STTService(provider=provider, settings=Settings(_env_file=None))
    result = await service.transcribe_audio(
        b"RIFF-fake-wav",
        filename="clinic.wav",
        content_type="audio/wav",
        language=language,
    )

    assert provider.calls[0]["language_code"] == expected_bcp47
    assert provider.calls[0]["mode"] == expected_mode
    assert result.text == expected_text


@pytest.mark.anyio
async def test_stt_and_tts_providers_are_independent() -> None:
    """Verify STT can be configured/healthy without TTS credentials and vice versa."""
    stt_only_settings = Settings(_env_file=None, SARVAM_API_KEY="sarvam-only", FISH_AUDIO_API_KEY=None)
    tts_only_settings = Settings(_env_file=None, SARVAM_API_KEY=None, FISH_AUDIO_API_KEY="fish-only")

    sarvam_client = SarvamSTTClient(settings=stt_only_settings)
    fish_for_stt_only = FishAudioTTSClient(settings=stt_only_settings)
    assert await sarvam_client.health_check() is True
    assert await fish_for_stt_only.health_check() is False

    fish_client = FishAudioTTSClient(settings=tts_only_settings)
    sarvam_for_tts_only = SarvamSTTClient(settings=tts_only_settings)
    assert await fish_client.health_check() is True
    assert await sarvam_for_tts_only.health_check() is False

    # Verify services instantiate independently
    stt_service = STTService(provider=_FakeSTTProvider(), settings=stt_only_settings)
    assert stt_service is not None

    class _DummyTTS:
        async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
            raise NotImplementedError

        async def health_check(self) -> bool:
            return True

    tts_service = TTSService(provider=_DummyTTS(), settings=tts_only_settings)
    assert tts_service is not None

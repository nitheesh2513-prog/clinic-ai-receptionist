"""Provider-agnostic text-to-speech interfaces and result models."""

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class TTSResult:
    """Generated speech audio and metadata returned by a TTS provider."""

    audio_bytes: bytes
    content_type: str
    audio_format: str
    sample_rate: int
    provider: str
    model: str
    voice_id: str | None
    language: str
    text_length: int
    latency_ms: float


@runtime_checkable
class TTSProvider(Protocol):
    """Abstract interface for text-to-speech providers."""

    async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
        """Convert input text into speech audio bytes."""
        ...

    async def health_check(self) -> bool:
        """Verify provider configuration and readiness without billable synthesis."""
        ...

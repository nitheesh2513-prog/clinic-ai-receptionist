"""Provider-agnostic speech-to-text interfaces and normalized result models."""

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class STTResult:
    """Normalized transcription result returned by an STT provider."""

    text: str
    language_code: str | None
    provider: str
    model: str
    mode: str
    request_id: str | None = None
    words: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: float = 0.0


@runtime_checkable
class STTProvider(Protocol):
    """Abstract interface for speech-to-text providers."""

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
        """Transcribe audio bytes into normalized text and metadata."""
        ...

    async def health_check(self) -> bool:
        """Verify provider configuration and readiness without billable transcription."""
        ...

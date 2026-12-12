"""Pydantic schemas for voice and TTS endpoints."""

from typing import Literal

from pydantic import BaseModel, Field


class TTSRequest(BaseModel):
    """Request payload for text-to-speech synthesis."""

    text: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Text to synthesize into speech.",
    )
    language: Literal["ta", "ta-en", "en"] = Field(
        default="ta-en",
        description="Target language: Tamil ('ta'), Tanglish ('ta-en'), or English ('en').",
    )


class STTResponse(BaseModel):
    """Normalized response payload for speech-to-text transcription."""

    text: str
    language_code: str | None = None
    provider: str
    model: str
    mode: str
    request_id: str | None = None
    latency_ms: float

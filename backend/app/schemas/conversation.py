"""Pydantic schemas for conversation endpoints."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.conversation.intents import ReceptionistIntent


class ConversationMessageRequest(BaseModel):
    """Request payload for sending a message to the Clinic AI Receptionist."""

    session_id: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=2000)
    clinic_id: str = Field(default="default-clinic", min_length=1, max_length=64)
    language: Literal["ta", "ta-en", "en"] | None = None


class ConversationMessageResponse(BaseModel):
    """Structured response from the Clinic AI Receptionist."""

    session_id: str
    clinic_id: str
    reply_text: str
    intent: ReceptionistIntent
    language: str
    requires_escalation: bool
    is_emergency: bool
    tool_calls_executed: list[dict[str, Any]] = Field(default_factory=list)
    history_length: int
    provider: str
    model: str
    latency_ms: float


class ConversationResetRequest(BaseModel):
    """Request payload for resetting a conversation session."""

    session_id: str = Field(..., min_length=1, max_length=64)
    clinic_id: str = Field(default="default-clinic", min_length=1, max_length=64)


class ConversationResetResponse(BaseModel):
    """Response confirming session reset."""

    session_id: str
    clinic_id: str
    cleared: bool


class ConversationHealthResponse(BaseModel):
    """Health status for the conversation and LLM subsystem."""

    status: str
    llm_provider: str
    llm_model: str
    llm_configured: bool

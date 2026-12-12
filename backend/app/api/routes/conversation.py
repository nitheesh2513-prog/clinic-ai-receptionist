"""Conversation API routes for the Clinic AI Receptionist."""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_app_settings, get_conversation_manager
from app.auth.tts_guard import verify_tts_access
from app.conversation.manager import ConversationManager
from app.core.config import Settings
from app.schemas.conversation import (
    ConversationHealthResponse,
    ConversationMessageRequest,
    ConversationMessageResponse,
    ConversationResetRequest,
    ConversationResetResponse,
)

router = APIRouter(prefix="/conversation", tags=["Conversation"])


@router.post(
    "/message",
    response_model=ConversationMessageResponse,
    summary="Send a message to the Clinic AI Receptionist",
    dependencies=[Depends(verify_tts_access)],
)
async def send_conversation_message(
    payload: ConversationMessageRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
) -> ConversationMessageResponse:
    """Process a patient/caller message with intent detection, safety rules, and LLM reply."""
    result = await manager.handle_message(
        session_id=payload.session_id,
        message=payload.message,
        clinic_id=payload.clinic_id,
        language=payload.language,
    )
    return ConversationMessageResponse(
        session_id=result.session_id,
        clinic_id=result.clinic_id,
        reply_text=result.reply_text,
        intent=result.intent,
        language=result.language,
        requires_escalation=result.requires_escalation,
        is_emergency=result.is_emergency,
        tool_calls_executed=result.tool_calls_executed,
        history_length=result.history_length,
        provider=result.provider,
        model=result.model,
        latency_ms=result.latency_ms,
    )


@router.post(
    "/reset",
    response_model=ConversationResetResponse,
    summary="Reset a conversation session",
    dependencies=[Depends(verify_tts_access)],
)
async def reset_conversation(
    payload: ConversationResetRequest,
    manager: ConversationManager = Depends(get_conversation_manager),
) -> ConversationResetResponse:
    """Clear conversation history for a specific clinic and session."""
    cleared = manager.reset_session(
        session_id=payload.session_id,
        clinic_id=payload.clinic_id,
    )
    return ConversationResetResponse(
        session_id=payload.session_id.strip(),
        clinic_id=payload.clinic_id.strip(),
        cleared=cleared,
    )


@router.get(
    "/health",
    response_model=ConversationHealthResponse,
    summary="Conversation and LLM subsystem health check",
)
async def conversation_health(
    manager: ConversationManager = Depends(get_conversation_manager),
    settings: Settings = Depends(get_app_settings),
) -> ConversationHealthResponse:
    """Return LLM provider configuration status without making billable calls."""
    configured = await manager.health_check()
    return ConversationHealthResponse(
        status="ok" if configured else "degraded",
        llm_provider=settings.LLM_PROVIDER,
        llm_model=settings.LLM_MODEL,
        llm_configured=configured,
    )

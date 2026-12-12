"""Conversation Manager orchestrating intent, safety, LLM, tools, and memory."""

from dataclasses import dataclass, field
from typing import Any

from app.conversation.intents import ReceptionistIntent, classify_intent
from app.conversation.memory import InMemoryConversationStore, validate_identifier
from app.conversation.prompt import (
    ClinicPromptConfig,
    build_grounded_clinic_prompt,
    build_receptionist_system_prompt,
)
from app.conversation.tools import (
    ToolRegistry,
    create_appointment_tool_registry,
    create_default_tool_registry,
)
from app.core.config import Settings
from app.core.exceptions import InputValidationError, ToolExecutionError
from app.core.logging import get_logger
from app.integrations.llm.base import LLMMessage, LLMProvider
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.patient_service import PatientService

_EMERGENCY_RESPONSES: dict[str, str] = {
    "ta": (
        "இது அவசர மருத்துவ நிலையாக இருக்கலாம். தயவுசெய்து உடனடியாக அருகிலுள்ள "
        "அவசர சிகிச்சை பிரிவிற்கு செல்லவும் அல்லது 108 / 112 அவசர எண்ணை அழைக்கவும்."
    ),
    "ta-en": (
        "Idhu emergency situation-aa irukkalaam. Please udane pakkathula irukkara "
        "emergency hospital-ku pogunga illana 108 / 112 call pannunga."
    ),
    "en": (
        "This may be a medical emergency. Please call emergency services (108 / 112) "
        "or go to the nearest emergency room immediately."
    ),
}


@dataclass(frozen=True, slots=True)
class ConversationTurnResult:
    """Normalized output from a single receptionist conversation turn."""

    session_id: str
    clinic_id: str
    reply_text: str
    intent: ReceptionistIntent
    language: str
    requires_escalation: bool
    is_emergency: bool
    tool_calls_executed: list[dict[str, Any]] = field(default_factory=list)
    history_length: int = 0
    provider: str = "unknown"
    model: str = "unknown"
    latency_ms: float = 0.0


class ConversationManager:
    """Coordinates isolated session context, safety rules, intent, and LLM responses."""

    def __init__(
        self,
        llm_provider: LLMProvider,
        store: InMemoryConversationStore,
        settings: Settings,
        tool_registry: ToolRegistry | None = None,
        prompt_config: ClinicPromptConfig | None = None,
        knowledge_service: ClinicKnowledgeService | None = None,
        availability_service: AvailabilityService | None = None,
        booking_service: BookingService | None = None,
        patient_service: PatientService | None = None,
    ) -> None:
        self._llm = llm_provider
        self._store = store
        self._settings = settings
        self._tools = tool_registry or create_default_tool_registry()
        self._prompt_config = prompt_config or ClinicPromptConfig()
        self._knowledge = knowledge_service
        self._availability = availability_service
        self._booking = booking_service
        self._patient = patient_service
        self._logger = get_logger("app.conversation.manager")

    async def handle_message(
        self,
        *,
        session_id: str,
        message: str,
        clinic_id: str = "default-clinic",
        language: str | None = None,
        patient_verified: bool = False,
    ) -> ConversationTurnResult:
        """Process a user message within an isolated clinic/session context."""
        valid_session = validate_identifier(session_id, "session_id")
        valid_clinic = validate_identifier(clinic_id, "clinic_id")

        cleaned_message = message.strip()
        if not cleaned_message:
            raise InputValidationError("Message cannot be empty.")

        if len(cleaned_message) > self._settings.CONVERSATION_MAX_MESSAGE_LENGTH:
            raise InputValidationError(
                f"Message exceeds maximum length of {self._settings.CONVERSATION_MAX_MESSAGE_LENGTH} characters."
            )

        if language is not None and language not in self._settings.SUPPORTED_LANGUAGES:
            supported = ", ".join(self._settings.SUPPORTED_LANGUAGES)
            raise InputValidationError(f"Unsupported language '{language}'. Supported: {supported}")

        classification = classify_intent(cleaned_message, language_hint=language)
        resolved_lang = language or classification.detected_language

        # Emergency safety short-circuit: never keep an emergency caller in a normal flow
        if classification.is_emergency:
            emergency_reply = _EMERGENCY_RESPONSES.get(resolved_lang, _EMERGENCY_RESPONSES["en"])
            history_len = self._store.append_turn(
                valid_clinic, valid_session, cleaned_message, emergency_reply
            )
            self._logger.warning(
                "Emergency indicator detected (clinic=%s, session=%s, lang=%s)",
                valid_clinic,
                valid_session,
                resolved_lang,
            )
            return ConversationTurnResult(
                session_id=valid_session,
                clinic_id=valid_clinic,
                reply_text=emergency_reply,
                intent=classification.intent,
                language=resolved_lang,
                requires_escalation=True,
                is_emergency=True,
                history_length=history_len,
                provider="safety_guard",
                model="deterministic",
                latency_ms=0.0,
            )

        history = self._store.get_history(valid_clinic, valid_session)
        messages = [*history, LLMMessage(role="user", content=cleaned_message)]

        clinic_cfg = (
            self._knowledge.get_optional_config(valid_clinic)
            if self._knowledge is not None
            else None
        )
        active_tools = self._tools
        booking_enabled = (
            clinic_cfg is not None
            and self._knowledge is not None
            and self._availability is not None
            and self._booking is not None
        )
        if clinic_cfg is not None and self._knowledge is not None:
            knowledge = self._knowledge.query_knowledge(
                valid_clinic,
                cleaned_message,
                intent=classification.intent,
            )
            system_prompt = build_grounded_clinic_prompt(
                clinic_cfg,
                knowledge,
                language=resolved_lang,
                has_conversation_history=bool(history),
                appointment_booking_enabled=booking_enabled,
                patient_management_enabled=self._patient is not None,
            )
            if booking_enabled:
                assert self._availability is not None and self._booking is not None
                active_tools = create_appointment_tool_registry(
                    scoped_clinic_id=valid_clinic,
                    knowledge_service=self._knowledge,
                    availability_service=self._availability,
                    booking_service=self._booking,
                    patient_service=self._patient,
                    identity_verified=patient_verified,
                )
        else:
            clinic_prompt_cfg = ClinicPromptConfig(
                clinic_id=valid_clinic,
                clinic_name=self._prompt_config.clinic_name,
                verified_timings=self._prompt_config.verified_timings,
                verified_location=self._prompt_config.verified_location,
                emergency_guidance=self._prompt_config.emergency_guidance,
            )
            system_prompt = build_receptionist_system_prompt(
                clinic_prompt_cfg,
                language=resolved_lang,
            )
        tool_defs = active_tools.list_definitions()

        llm_response = await self._llm.generate(
            messages,
            system_prompt=system_prompt,
            tools=tool_defs or None,
        )

        executed_tools: list[dict[str, Any]] = []
        reply_text = llm_response.text

        if llm_response.tool_calls:
            tool_messages: list[LLMMessage] = []
            for call in llm_response.tool_calls:
                try:
                    output = await active_tools.execute(call.name, call.arguments)
                    executed_tools.append({"name": call.name, "status": "ok", "result": output})
                    tool_messages.append(
                        LLMMessage(role="tool", tool_name=call.name, content=str(output))
                    )
                except ToolExecutionError as exc:
                    self._logger.warning(
                        "Rejected tool call '%s' (clinic=%s, session=%s): %s",
                        call.name,
                        valid_clinic,
                        valid_session,
                        exc.message,
                    )
                    executed_tools.append({"name": call.name, "status": "rejected", "error": exc.message})

            if tool_messages and not reply_text:
                followup = await self._llm.generate(
                    [*messages, *tool_messages],
                    system_prompt=system_prompt,
                    tools=None,
                )
                reply_text = followup.text

        if not reply_text:
            reply_text = (
                "Thank you for contacting the clinic. Could you please clarify how I may assist you?"
            )

        history_len = self._store.append_turn(
            valid_clinic, valid_session, cleaned_message, reply_text
        )

        self._logger.info(
            "Conversation turn completed (clinic=%s, session=%s, intent=%s, lang=%s, history=%d)",
            valid_clinic,
            valid_session,
            classification.intent.value,
            resolved_lang,
            history_len,
        )

        return ConversationTurnResult(
            session_id=valid_session,
            clinic_id=valid_clinic,
            reply_text=reply_text,
            intent=classification.intent,
            language=resolved_lang,
            requires_escalation=classification.requires_escalation,
            is_emergency=False,
            tool_calls_executed=executed_tools,
            history_length=history_len,
            provider=llm_response.provider,
            model=llm_response.model,
            latency_ms=llm_response.latency_ms,
        )

    def reset_session(self, *, session_id: str, clinic_id: str = "default-clinic") -> bool:
        """Reset conversation history for a specific clinic and session."""
        return self._store.reset_session(clinic_id, session_id)

    async def health_check(self) -> bool:
        """Check whether the underlying LLM provider is configured."""
        return await self._llm.health_check()

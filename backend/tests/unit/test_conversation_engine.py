"""Unit tests for ConversationManager, intents, prompt safety, memory, and tools."""

import pytest

from app.conversation.intents import ReceptionistIntent, classify_intent
from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.conversation.tools import create_default_tool_registry
from app.core.config import Settings
from app.core.exceptions import InputValidationError, ToolExecutionError
from app.integrations.llm.base import LLMMessage, LLMResponse, LLMToolCall, LLMToolDefinition


class _FakeLLMProvider:
    def __init__(self, reply: str = "Vanakkam! How can I assist you?", tool_calls=None) -> None:
        self.reply = reply
        self.tool_calls = tool_calls or []
        self.calls: list[dict] = []

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        system_prompt: str,
        tools: list[LLMToolDefinition] | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "messages": list(messages),
                "system_prompt": system_prompt,
                "tools": tools,
            }
        )
        return LLMResponse(
            text=self.reply,
            provider="fake_llm",
            model="fake-model",
            tool_calls=list(self.tool_calls),
            latency_ms=4.2,
        )

    async def health_check(self) -> bool:
        return True


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("lang", "text", "expected_intent"),
    [
        ("ta", "வணக்கம்! மருத்துவமனை நேரம் என்ன?", ReceptionistIntent.CLINIC_TIMINGS),
        ("ta-en", "Vanakkam! Enakku appointment book pannanum.", ReceptionistIntent.APPOINTMENT_REQUEST),
        ("en", "Hello! Where is the clinic located?", ReceptionistIntent.LOCATION_ENQUIRY),
    ],
)
async def test_multilingual_inputs_and_intent_detection(
    lang: str, text: str, expected_intent: ReceptionistIntent
) -> None:
    """Verify Tamil, Tanglish, and English inputs are processed with accurate intents."""
    llm = _FakeLLMProvider(reply="Sure, I can help with that.")
    store = InMemoryConversationStore(max_history_messages=10)
    manager = ConversationManager(llm, store, Settings(_env_file=None))

    result = await manager.handle_message(session_id="sess-1", message=text, language=lang)
    assert result.intent == expected_intent
    assert result.language == lang
    assert result.reply_text == "Sure, I can help with that."
    assert result.history_length == 2


@pytest.mark.anyio
async def test_conversation_context_retention_and_history_limit() -> None:
    """Verify history is retained across turns and truncated at max_history_messages."""
    llm = _FakeLLMProvider(reply="Noted.")
    store = InMemoryConversationStore(max_history_messages=4)
    manager = ConversationManager(llm, store, Settings(_env_file=None))

    await manager.handle_message(session_id="s1", message="Turn 1")
    await manager.handle_message(session_id="s1", message="Turn 2")
    res3 = await manager.handle_message(session_id="s1", message="Turn 3")

    assert res3.history_length == 4
    # Third LLM call should see the 4 truncated messages + current user message = 5
    assert len(llm.calls[2]["messages"]) == 5


@pytest.mark.anyio
async def test_session_and_clinic_isolation() -> None:
    """Verify different sessions and clinics cannot see each other's conversation history."""
    llm = _FakeLLMProvider(reply="Reply")
    store = InMemoryConversationStore(max_history_messages=20)
    manager = ConversationManager(llm, store, Settings(_env_file=None))

    await manager.handle_message(clinic_id="clinic-a", session_id="shared-id", message="Secret A")
    await manager.handle_message(clinic_id="clinic-b", session_id="shared-id", message="Hello B")
    await manager.handle_message(clinic_id="clinic-a", session_id="other-id", message="Hello Other")

    # clinic-b call should only have 1 message (its own)
    assert len(llm.calls[1]["messages"]) == 1
    assert llm.calls[1]["messages"][0].content == "Hello B"
    # clinic-a other-id should only have 1 message
    assert len(llm.calls[2]["messages"]) == 1


@pytest.mark.anyio
async def test_empty_input_and_invalid_session_ids_rejected() -> None:
    """Verify empty messages and malformed session/clinic IDs fail validation."""
    manager = ConversationManager(_FakeLLMProvider(), InMemoryConversationStore(), Settings(_env_file=None))

    with pytest.raises(InputValidationError, match="cannot be empty"):
        await manager.handle_message(session_id="s1", message="   ")

    with pytest.raises(InputValidationError, match="session_id"):
        await manager.handle_message(session_id="invalid session!", message="Hello")

    with pytest.raises(InputValidationError, match="clinic_id"):
        await manager.handle_message(session_id="s1", clinic_id="../bad", message="Hello")


@pytest.mark.anyio
async def test_medical_safety_prompt_and_unknown_intent() -> None:
    """Verify medical safety rules in system prompt and UNKNOWN intent handling."""
    llm = _FakeLLMProvider(reply="I am an administrative receptionist and cannot give medical advice.")
    manager = ConversationManager(llm, InMemoryConversationStore(), Settings(_env_file=None))

    res_med = await manager.handle_message(
        session_id="s1",
        message="Can you prescribe a tablet for my fever and check my blood report?",
    )
    assert res_med.intent == ReceptionistIntent.MEDICAL_QUESTION
    assert res_med.requires_escalation is True
    prompt = llm.calls[0]["system_prompt"]
    assert "NEVER diagnose" in prompt
    assert "NEVER prescribe" in prompt

    res_unknown = await manager.handle_message(session_id="s2", message="xyzzy 12345")
    assert res_unknown.intent == ReceptionistIntent.UNKNOWN


@pytest.mark.anyio
async def test_emergency_escalation_and_human_handoff() -> None:
    """Verify emergency indicators short-circuit LLM and human handoff flags escalation."""
    llm = _FakeLLMProvider(reply="Connecting you to clinic staff.")
    manager = ConversationManager(llm, InMemoryConversationStore(), Settings(_env_file=None))

    emerg = await manager.handle_message(
        session_id="s-emerg",
        message="My father is having severe chest pain and breathing difficulty!",
        language="en",
    )
    assert emerg.intent == ReceptionistIntent.EMERGENCY_INDICATOR
    assert emerg.is_emergency is True
    assert emerg.requires_escalation is True
    assert "108" in emerg.reply_text
    assert len(llm.calls) == 0  # Short-circuited safely without calling LLM

    handoff = await manager.handle_message(
        session_id="s-handoff",
        message="Please transfer me to a human receptionist.",
        language="en",
    )
    assert handoff.intent == ReceptionistIntent.HUMAN_HANDOFF
    assert handoff.requires_escalation is True


@pytest.mark.anyio
async def test_safe_tool_calling_allowlist_and_rejection() -> None:
    """Verify allowlisted tools execute with Pydantic validation and unknown tools are rejected."""
    registry = create_default_tool_registry()
    ok = await registry.execute("check_receptionist_capabilities", {"topic": "languages"})
    assert ok["administrative_only"] is True

    with pytest.raises(ToolExecutionError, match="not allowlisted"):
        await registry.execute("execute_raw_sql", {"query": "DROP TABLE patients;"})

    # Verify ConversationManager rejects non-allowlisted tool calls from LLM safely
    llm = _FakeLLMProvider(
        reply="I can help with clinic enquiries.",
        tool_calls=[
            LLMToolCall(name="check_receptionist_capabilities", arguments={"topic": "general"}),
            LLMToolCall(name="arbitrary_shell_exec", arguments={"cmd": "rm -rf /"}),
        ],
    )
    manager = ConversationManager(llm, InMemoryConversationStore(), Settings(_env_file=None))
    res = await manager.handle_message(session_id="s-tool", message="What can you do?", language="en")

    assert len(res.tool_calls_executed) == 2
    assert res.tool_calls_executed[0]["status"] == "ok"
    assert res.tool_calls_executed[1]["status"] == "rejected"

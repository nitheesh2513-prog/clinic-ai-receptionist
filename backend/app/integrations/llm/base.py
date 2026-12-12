"""Provider-agnostic LLM interfaces and standardized message/response models."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class LLMMessage:
    """Single message in a conversation context."""

    role: Literal["user", "assistant", "tool"]
    content: str
    tool_name: str | None = None


@dataclass(frozen=True, slots=True)
class LLMToolDefinition:
    """Declarative tool schema exposed to an LLM provider."""

    name: str
    description: str
    parameters_schema: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LLMToolCall:
    """Structured tool invocation requested by an LLM."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Standardized response returned by any LLM provider adapter."""

    text: str
    provider: str
    model: str
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    latency_ms: float = 0.0


@runtime_checkable
class LLMProvider(Protocol):
    """Abstract interface for replaceable LLM providers."""

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        system_prompt: str,
        tools: list[LLMToolDefinition] | None = None,
    ) -> LLMResponse:
        """Generate a response from the LLM given conversation messages and system prompt."""
        ...

    async def health_check(self) -> bool:
        """Verify provider configuration is present without making a billable call."""
        ...

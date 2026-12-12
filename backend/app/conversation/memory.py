"""Isolated in-memory conversation session store with history truncation."""

import re
import threading
from collections import defaultdict

from app.core.exceptions import InputValidationError
from app.integrations.llm.base import LLMMessage

_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def validate_identifier(value: str, field_name: str) -> str:
    """Validate session_id or clinic_id format to prevent injection or key collisions."""
    cleaned = value.strip()
    if not cleaned or not _ID_PATTERN.match(cleaned):
        raise InputValidationError(
            f"Invalid {field_name}. Must be 1-64 alphanumeric, '-' or '_' characters."
        )
    return cleaned


class InMemoryConversationStore:
    """Thread-safe, clinic- and session-isolated in-memory conversation history."""

    def __init__(self, max_history_messages: int = 20) -> None:
        self._max_history_messages = max_history_messages
        self._sessions: dict[tuple[str, str], list[LLMMessage]] = defaultdict(list)
        self._lock = threading.Lock()

    def get_history(self, clinic_id: str, session_id: str) -> list[LLMMessage]:
        """Return a copy of the conversation history for (clinic_id, session_id)."""
        key = (
            validate_identifier(clinic_id, "clinic_id"),
            validate_identifier(session_id, "session_id"),
        )
        with self._lock:
            return list(self._sessions.get(key, []))

    def append_turn(
        self,
        clinic_id: str,
        session_id: str,
        user_message: str,
        assistant_message: str,
    ) -> int:
        """Append user and assistant messages and enforce history truncation limit."""
        key = (
            validate_identifier(clinic_id, "clinic_id"),
            validate_identifier(session_id, "session_id"),
        )
        with self._lock:
            history = self._sessions[key]
            history.append(LLMMessage(role="user", content=user_message))
            history.append(LLMMessage(role="assistant", content=assistant_message))
            if len(history) > self._max_history_messages:
                self._sessions[key] = history[-self._max_history_messages :]
            return len(self._sessions[key])

    def reset_session(self, clinic_id: str, session_id: str) -> bool:
        """Clear conversation history for (clinic_id, session_id). Returns True if existed."""
        key = (
            validate_identifier(clinic_id, "clinic_id"),
            validate_identifier(session_id, "session_id"),
        )
        with self._lock:
            return self._sessions.pop(key, None) is not None

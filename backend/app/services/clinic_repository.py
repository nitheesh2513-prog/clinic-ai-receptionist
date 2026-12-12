"""Multi-clinic isolated configuration repository."""

import threading
from typing import Protocol, runtime_checkable

from app.conversation.memory import validate_identifier
from app.core.exceptions import ClinicNotFoundError
from app.schemas.clinic import ClinicConfig


@runtime_checkable
class ClinicRepository(Protocol):
    """Abstract repository interface for future database-backed multi-clinic storage."""

    def get_clinic(self, clinic_id: str) -> ClinicConfig:
        """Retrieve a clinic configuration by clinic_id or raise ClinicNotFoundError."""
        ...

    def get_clinic_optional(self, clinic_id: str) -> ClinicConfig | None:
        """Retrieve a clinic configuration if it exists, otherwise return None."""
        ...

    def upsert_clinic(self, config: ClinicConfig) -> ClinicConfig:
        """Create or update a clinic configuration."""
        ...

    def list_clinic_ids(self) -> list[str]:
        """Return all configured clinic identifiers."""
        ...

    def delete_clinic(self, clinic_id: str) -> bool:
        """Remove a clinic configuration by clinic_id."""
        ...


class InMemoryClinicRepository:
    """Thread-safe, strictly isolated in-memory clinic configuration store."""

    def __init__(self, initial_clinics: list[ClinicConfig] | None = None) -> None:
        self._clinics: dict[str, ClinicConfig] = {}
        self._lock = threading.Lock()
        for clinic in initial_clinics or []:
            self.upsert_clinic(clinic)

    def get_clinic(self, clinic_id: str) -> ClinicConfig:
        """Return a deep copy of the clinic config or raise ClinicNotFoundError."""
        valid_id = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            clinic = self._clinics.get(valid_id)
            if clinic is None:
                raise ClinicNotFoundError(valid_id)
            return clinic.model_copy(deep=True)

    def get_clinic_optional(self, clinic_id: str) -> ClinicConfig | None:
        """Return a deep copy of the clinic config if present, else None."""
        valid_id = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            clinic = self._clinics.get(valid_id)
            return clinic.model_copy(deep=True) if clinic is not None else None

    def upsert_clinic(self, config: ClinicConfig) -> ClinicConfig:
        """Store a deep copy of the clinic configuration keyed by clinic_id."""
        valid_id = validate_identifier(config.clinic_id, "clinic_id")
        stored = config.model_copy(deep=True)
        with self._lock:
            self._clinics[valid_id] = stored
            return stored.model_copy(deep=True)

    def list_clinic_ids(self) -> list[str]:
        """List all configured clinic IDs."""
        with self._lock:
            return sorted(self._clinics.keys())

    def delete_clinic(self, clinic_id: str) -> bool:
        """Delete a clinic configuration if present."""
        valid_id = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            return self._clinics.pop(valid_id, None) is not None

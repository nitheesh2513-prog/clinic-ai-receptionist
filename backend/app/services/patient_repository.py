"""Clinic-scoped patient repository with duplicate-phone prevention.

NOTE: InMemoryPatientRepository is intended for development and testing only.
Records are lost on server restart. Persistent Supabase/PostgreSQL storage
will replace this implementation when database credentials are configured.
"""

import threading
import uuid
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from app.conversation.memory import validate_identifier
from app.core.exceptions import InputValidationError, PatientNotFoundError
from app.schemas.patient import PatientGender, PatientRecord


@runtime_checkable
class PatientRepository(Protocol):
    """Abstract patient repository interface."""

    def get_by_id(self, clinic_id: str, patient_id: str) -> PatientRecord:
        """Retrieve a patient scoped strictly to clinic_id."""
        ...

    def get_by_phone(self, clinic_id: str, normalized_phone: str) -> PatientRecord | None:
        """Retrieve a patient by exact normalized phone within clinic_id."""
        ...

    def search(
        self,
        clinic_id: str,
        *,
        patient_id: str | None = None,
        normalized_phone: str | None = None,
        patient_name: str | None = None,
    ) -> list[PatientRecord]:
        """Search patients within clinic_id."""
        ...

    def create(
        self,
        *,
        clinic_id: str,
        patient_name: str,
        phone_number: str,
        email: str | None,
        date_of_birth: date | None,
        gender: PatientGender | None,
        now: datetime,
    ) -> PatientRecord:
        """Create a new clinic-scoped patient record."""
        ...

    def update(
        self,
        clinic_id: str,
        patient_id: str,
        *,
        patient_name: str | None = None,
        phone_number: str | None = None,
        email: str | None = None,
        date_of_birth: date | None = None,
        gender: PatientGender | None = None,
        now: datetime,
    ) -> PatientRecord:
        """Update permitted fields on a clinic-scoped patient record."""
        ...


class InMemoryPatientRepository:
    """Thread-safe in-memory patient store with per-clinic phone uniqueness."""

    def __init__(self) -> None:
        self._patients: dict[tuple[str, str], PatientRecord] = {}
        self._phone_index: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()

    def get_by_id(self, clinic_id: str, patient_id: str) -> PatientRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_patient = validate_identifier(patient_id, "patient_id")
        with self._lock:
            rec = self._patients.get((valid_clinic, valid_patient))
            if rec is None:
                raise PatientNotFoundError(valid_patient)
            return rec.model_copy(deep=True)

    def get_by_phone(self, clinic_id: str, normalized_phone: str) -> PatientRecord | None:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            pid = self._phone_index.get((valid_clinic, normalized_phone))
            if pid is None:
                return None
            rec = self._patients.get((valid_clinic, pid))
            return rec.model_copy(deep=True) if rec is not None else None

    def search(
        self,
        clinic_id: str,
        *,
        patient_id: str | None = None,
        normalized_phone: str | None = None,
        patient_name: str | None = None,
    ) -> list[PatientRecord]:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            results: list[PatientRecord] = []
            for (c_id, p_id), rec in self._patients.items():
                if c_id != valid_clinic:
                    continue
                if patient_id and p_id != patient_id.strip():
                    continue
                if normalized_phone and rec.phone_number != normalized_phone:
                    continue
                if patient_name and patient_name.strip().lower() not in rec.patient_name.lower():
                    continue
                results.append(rec.model_copy(deep=True))
            return results

    def create(
        self,
        *,
        clinic_id: str,
        patient_name: str,
        phone_number: str,
        email: str | None,
        date_of_birth: date | None,
        gender: PatientGender | None,
        now: datetime,
    ) -> PatientRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            if (valid_clinic, phone_number) in self._phone_index:
                raise InputValidationError(
                    "A patient with this phone number is already registered in this clinic."
                )
            patient_id = f"pat_{uuid.uuid4().hex[:12]}"
            record = PatientRecord(
                patient_id=patient_id,
                clinic_id=valid_clinic,
                patient_name=patient_name,
                phone_number=phone_number,
                email=email,
                date_of_birth=date_of_birth,
                gender=gender,
                patient_status="ACTIVE",
                created_at=now,
                updated_at=now,
            )
            self._patients[(valid_clinic, patient_id)] = record
            self._phone_index[(valid_clinic, phone_number)] = patient_id
            return record.model_copy(deep=True)

    def update(
        self,
        clinic_id: str,
        patient_id: str,
        *,
        patient_name: str | None = None,
        phone_number: str | None = None,
        email: str | None = None,
        date_of_birth: date | None = None,
        gender: PatientGender | None = None,
        now: datetime,
    ) -> PatientRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_patient = validate_identifier(patient_id, "patient_id")
        with self._lock:
            existing = self._patients.get((valid_clinic, valid_patient))
            if existing is None:
                raise PatientNotFoundError(valid_patient)

            if phone_number is not None and phone_number != existing.phone_number:
                other_id = self._phone_index.get((valid_clinic, phone_number))
                if other_id is not None and other_id != valid_patient:
                    raise InputValidationError(
                        "Another patient in this clinic already uses this phone number."
                    )
                self._phone_index.pop((valid_clinic, existing.phone_number), None)
                self._phone_index[(valid_clinic, phone_number)] = valid_patient

            updated = existing.model_copy(
                update={
                    "patient_name": patient_name if patient_name is not None else existing.patient_name,
                    "phone_number": phone_number if phone_number is not None else existing.phone_number,
                    "email": email if email is not None else existing.email,
                    "date_of_birth": date_of_birth if date_of_birth is not None else existing.date_of_birth,
                    "gender": gender if gender is not None else existing.gender,
                    "updated_at": now,
                }
            )
            self._patients[(valid_clinic, valid_patient)] = updated
            return updated.model_copy(deep=True)

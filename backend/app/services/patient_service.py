"""Clinic-scoped administrative Patient Management Service."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.exceptions import InputValidationError, PatientVerificationError
from app.core.logging import get_logger
from app.schemas.patient import (
    PatientAppointmentsResponse,
    PatientCreateRequest,
    PatientRecord,
    PatientRegistrationResponse,
    PatientSearchResult,
    PatientUpdateRequest,
)
from app.services.appointment_repository import AppointmentRepository
from app.services.clinic_repository import ClinicRepository
from app.services.patient_repository import PatientRepository
from app.utils.phone import mask_phone_number, normalize_phone_number


class PatientService:
    """Coordinates clinic-isolated patient registration, search, updates, and history."""

    def __init__(
        self,
        clinic_repo: ClinicRepository,
        patient_repo: PatientRepository,
        appointment_repo: AppointmentRepository,
    ) -> None:
        self._clinic_repo = clinic_repo
        self._patient_repo = patient_repo
        self._appointment_repo = appointment_repo
        self._logger = get_logger("app.services.patient")

    @staticmethod
    def _to_search_result(record: PatientRecord) -> PatientSearchResult:
        return PatientSearchResult(
            patient_id=record.patient_id,
            clinic_id=record.clinic_id,
            patient_name=record.patient_name,
            masked_phone=mask_phone_number(record.phone_number),
            patient_status=record.patient_status,
        )

    def register_patient(
        self,
        clinic_id: str,
        request: PatientCreateRequest,
    ) -> PatientRegistrationResponse:
        """Register a new patient in clinic_id or return existing match without duplicating."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        existing = self._patient_repo.get_by_phone(clinic.clinic_id, request.phone_number)
        if existing is not None:
            self._logger.info(
                "Patient registration matched existing record (clinic=%s, patient_id=%s)",
                clinic.clinic_id,
                existing.patient_id,
            )
            return PatientRegistrationResponse(
                status="EXISTING",
                patient=self._to_search_result(existing),
            )

        now_local = datetime.now(tz=ZoneInfo(clinic.timezone))
        created = self._patient_repo.create(
            clinic_id=clinic.clinic_id,
            patient_name=request.patient_name,
            phone_number=request.phone_number,
            email=request.email,
            date_of_birth=request.date_of_birth,
            gender=request.gender,
            now=now_local,
        )
        self._logger.info(
            "Patient registered (clinic=%s, patient_id=%s)",
            clinic.clinic_id,
            created.patient_id,
        )
        return PatientRegistrationResponse(
            status="CREATED",
            patient=self._to_search_result(created),
        )

    def search_patients(
        self,
        clinic_id: str,
        *,
        patient_id: str | None = None,
        phone_number: str | None = None,
        patient_name: str | None = None,
    ) -> list[PatientSearchResult]:
        """Search patients within clinic_id, returning minimal privacy-safe fields."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        normalized_phone: str | None = None
        if phone_number is not None and phone_number.strip():
            try:
                normalized_phone = normalize_phone_number(phone_number)
            except ValueError as exc:
                raise InputValidationError(str(exc)) from exc

        records = self._patient_repo.search(
            clinic.clinic_id,
            patient_id=patient_id,
            normalized_phone=normalized_phone,
            patient_name=patient_name,
        )
        return [self._to_search_result(rec) for rec in records]

    def get_patient_profile(
        self,
        clinic_id: str,
        patient_id: str,
        *,
        verified: bool = False,
    ) -> PatientRecord:
        """Retrieve full permitted patient profile only when identity is verified."""
        if not verified:
            raise PatientVerificationError()
        clinic = self._clinic_repo.get_clinic(clinic_id)
        return self._patient_repo.get_by_id(clinic.clinic_id, patient_id)

    def update_patient_profile(
        self,
        clinic_id: str,
        patient_id: str,
        request: PatientUpdateRequest,
        *,
        verified: bool = False,
    ) -> PatientRecord:
        """Update permitted patient fields only when identity is verified."""
        if not verified:
            raise PatientVerificationError()
        clinic = self._clinic_repo.get_clinic(clinic_id)
        now_local = datetime.now(tz=ZoneInfo(clinic.timezone))
        updated = self._patient_repo.update(
            clinic.clinic_id,
            patient_id,
            patient_name=request.patient_name,
            phone_number=request.phone_number,
            email=request.email,
            date_of_birth=request.date_of_birth,
            gender=request.gender,
            now=now_local,
        )
        self._logger.info(
            "Patient profile updated (clinic=%s, patient_id=%s)",
            clinic.clinic_id,
            updated.patient_id,
        )
        return updated

    def get_patient_appointments(
        self,
        clinic_id: str,
        patient_id: str,
        *,
        category: Literal["upcoming", "history", "all"] = "all",
        verified: bool = False,
    ) -> PatientAppointmentsResponse:
        """Retrieve upcoming or historical appointments only when identity is verified."""
        if not verified:
            raise PatientVerificationError()
        clinic = self._clinic_repo.get_clinic(clinic_id)
        self._patient_repo.get_by_id(clinic.clinic_id, patient_id)

        all_appts = self._appointment_repo.list_for_patient(clinic.clinic_id, patient_id)
        now_local = datetime.now(tz=ZoneInfo(clinic.timezone))
        today = now_local.date()
        now_hhmm = now_local.strftime("%H:%M")

        if category == "upcoming":
            filtered = [
                a
                for a in all_appts
                if a.appointment_status in ("PENDING", "CONFIRMED")
                and (
                    a.appointment_date > today
                    or (a.appointment_date == today and a.start_time >= now_hhmm)
                )
            ]
        elif category == "history":
            filtered = [
                a
                for a in all_appts
                if a.appointment_status in ("COMPLETED", "CANCELLED", "NO_SHOW")
                or a.appointment_date < today
                or (a.appointment_date == today and a.start_time < now_hhmm)
            ]
        else:
            filtered = all_appts

        return PatientAppointmentsResponse(
            clinic_id=clinic.clinic_id,
            patient_id=patient_id,
            category=category,
            appointments=filtered,
        )

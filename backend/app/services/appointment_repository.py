"""Appointment persistence repository with clinic isolation and atomic slot locking.

NOTE: InMemoryAppointmentRepository is intended for development and single-process
testing only. In-memory bookings are lost on server restart and do not provide
multi-server production safety; Phase 6+ will back this interface with PostgreSQL.
"""

import threading
import uuid
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from app.conversation.memory import validate_identifier
from app.core.exceptions import AppointmentNotFoundError, SlotUnavailableError
from app.schemas.appointment import AppointmentRecord


@runtime_checkable
class AppointmentRepository(Protocol):
    """Abstract appointment repository interface."""

    def list_for_doctor_on_date(
        self,
        clinic_id: str,
        doctor_id: str,
        appointment_date: date,
    ) -> list[AppointmentRecord]:
        """Return all non-cancelled appointments for a doctor on a given date."""
        ...

    def get_by_id(self, clinic_id: str, appointment_id: str) -> AppointmentRecord:
        """Retrieve an appointment scoped strictly to clinic_id."""
        ...

    def list_for_patient(
        self,
        clinic_id: str,
        patient_id: str,
    ) -> list[AppointmentRecord]:
        """Return all appointments linked to patient_id within clinic_id."""
        ...

    def list_for_clinic(
        self,
        clinic_id: str,
        *,
        doctor_id: str | None = None,
        appointment_date: date | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[AppointmentRecord]:
        """Return filtered appointments scoped to clinic_id."""
        ...

    def update_status(
        self,
        clinic_id: str,
        appointment_id: str,
        *,
        status: str,
        now: datetime,
    ) -> AppointmentRecord:
        """Update appointment status scoped to clinic_id."""
        ...

    def create_if_slot_free(
        self,
        *,
        clinic_id: str,
        doctor_id: str,
        patient_id: str | None = None,
        patient_name: str,
        patient_phone: str,
        appointment_date: date,
        start_time: str,
        end_time: str,
        reason_for_visit: str | None,
        timezone: str,
        now: datetime,
    ) -> AppointmentRecord:
        """Atomically verify no overlapping active booking exists and save."""
        ...


class InMemoryAppointmentRepository:
    """Thread-safe in-memory appointment store with per-repository atomic locking."""

    def __init__(self) -> None:
        self._appointments: dict[tuple[str, str], AppointmentRecord] = {}
        self._lock = threading.Lock()

    def list_for_doctor_on_date(
        self,
        clinic_id: str,
        doctor_id: str,
        appointment_date: date,
    ) -> list[AppointmentRecord]:
        """Return active (non-CANCELLED) appointments for a doctor on a date."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_doctor = validate_identifier(doctor_id, "doctor_id")
        with self._lock:
            return [
                record.model_copy(deep=True)
                for record in self._appointments.values()
                if record.clinic_id == valid_clinic
                and record.doctor_id == valid_doctor
                and record.appointment_date == appointment_date
                and record.appointment_status != "CANCELLED"
            ]

    def get_by_id(self, clinic_id: str, appointment_id: str) -> AppointmentRecord:
        """Return an appointment only if it belongs to clinic_id."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_appt = validate_identifier(appointment_id, "appointment_id")
        with self._lock:
            record = self._appointments.get((valid_clinic, valid_appt))
            if record is None:
                raise AppointmentNotFoundError(valid_appt)
            return record.model_copy(deep=True)

    def list_for_patient(
        self,
        clinic_id: str,
        patient_id: str,
    ) -> list[AppointmentRecord]:
        """Return all appointments linked to patient_id within clinic_id."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_patient = validate_identifier(patient_id, "patient_id")
        with self._lock:
            items = [
                record.model_copy(deep=True)
                for record in self._appointments.values()
                if record.clinic_id == valid_clinic and record.patient_id == valid_patient
            ]
            items.sort(key=lambda r: (r.appointment_date, r.start_time))
            return items

    def list_for_clinic(
        self,
        clinic_id: str,
        *,
        doctor_id: str | None = None,
        appointment_date: date | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[AppointmentRecord]:
        """Return filtered appointments scoped to clinic_id."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        q = (search or "").strip().lower()
        with self._lock:
            items = [
                rec.model_copy(deep=True)
                for rec in self._appointments.values()
                if rec.clinic_id == valid_clinic
                and (doctor_id is None or rec.doctor_id == doctor_id)
                and (appointment_date is None or rec.appointment_date == appointment_date)
                and (status is None or rec.appointment_status == status)
                and (
                    not q
                    or q in rec.patient_name.lower()
                    or q in rec.patient_phone.lower()
                )
            ]
            items.sort(key=lambda r: (r.appointment_date, r.start_time), reverse=True)
            return items

    def update_status(
        self,
        clinic_id: str,
        appointment_id: str,
        *,
        status: str,
        now: datetime,
    ) -> AppointmentRecord:
        """Update appointment status scoped to clinic_id."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_appt = validate_identifier(appointment_id, "appointment_id")
        with self._lock:
            rec = self._appointments.get((valid_clinic, valid_appt))
            if rec is None:
                raise AppointmentNotFoundError(valid_appt)
            updated = rec.model_copy(
                update={"appointment_status": status, "updated_at": now}
            )
            self._appointments[(valid_clinic, valid_appt)] = updated
            return updated.model_copy(deep=True)

    def create_if_slot_free(
        self,
        *,
        clinic_id: str,
        doctor_id: str,
        patient_id: str | None = None,
        patient_name: str,
        patient_phone: str,
        appointment_date: date,
        start_time: str,
        end_time: str,
        reason_for_visit: str | None,
        timezone: str,
        now: datetime,
    ) -> AppointmentRecord:
        """Atomically check overlap and persist a CONFIRMED appointment."""
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        valid_doctor = validate_identifier(doctor_id, "doctor_id")

        with self._lock:
            for existing in self._appointments.values():
                if (
                    existing.clinic_id == valid_clinic
                    and existing.doctor_id == valid_doctor
                    and existing.appointment_date == appointment_date
                    and existing.appointment_status != "CANCELLED"
                ):
                    if existing.start_time < end_time and start_time < existing.end_time:
                        raise SlotUnavailableError(
                            f"Slot {start_time}-{end_time} on {appointment_date.isoformat()} "
                            "is already booked."
                        )

            appointment_id = f"apt_{uuid.uuid4().hex[:12]}"
            record = AppointmentRecord(
                appointment_id=appointment_id,
                clinic_id=valid_clinic,
                doctor_id=valid_doctor,
                patient_id=patient_id,
                patient_name=patient_name,
                patient_phone=patient_phone,
                appointment_date=appointment_date,
                start_time=start_time,
                end_time=end_time,
                appointment_status="CONFIRMED",
                reason_for_visit=reason_for_visit,
                timezone=timezone,
                created_at=now,
                updated_at=now,
            )
            self._appointments[(valid_clinic, appointment_id)] = record
            return record.model_copy(deep=True)

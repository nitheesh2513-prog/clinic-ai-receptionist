"""Appointment booking service with tenant validation and double-booking prevention."""

from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.exceptions import ScheduleNotConfiguredError, SlotUnavailableError
from app.core.logging import get_logger
from app.schemas.appointment import AppointmentCreateRequest, AppointmentRecord
from app.services.appointment_repository import AppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.clinic_repository import ClinicRepository
from app.services.patient_repository import PatientRepository


class BookingService:
    """Coordinates clinic/doctor validation, slot rechecking, and atomic booking."""

    def __init__(
        self,
        clinic_repo: ClinicRepository,
        appointment_repo: AppointmentRepository,
        availability_service: AvailabilityService,
        patient_repo: PatientRepository | None = None,
        notification_scheduler=None,
    ) -> None:
        self._clinic_repo = clinic_repo
        self._appointment_repo = appointment_repo
        self._availability = availability_service
        self._patient_repo = patient_repo
        self._notification_scheduler = notification_scheduler
        self._logger = get_logger("app.services.booking")

    def book_appointment(
        self,
        clinic_id: str,
        request: AppointmentCreateRequest,
    ) -> AppointmentRecord:
        """Validate, recheck availability, and atomically book an appointment."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        if request.patient_id is not None and self._patient_repo is not None:
            self._patient_repo.get_by_id(clinic.clinic_id, request.patient_id)
        availability = self._availability.get_doctor_availability(
            clinic.clinic_id,
            request.doctor_id,
            request.appointment_date,
        )

        if not availability.schedule_configured:
            raise ScheduleNotConfiguredError(
                availability.message or "Doctor schedule is not configured."
            )

        matching_slot = next(
            (s for s in availability.available_slots if s.start_time == request.start_time),
            None,
        )
        if matching_slot is None:
            raise SlotUnavailableError(
                f"Slot {request.start_time} on {request.appointment_date.isoformat()} "
                "is unavailable."
            )

        now_local = datetime.now(tz=ZoneInfo(clinic.timezone))
        record = self._appointment_repo.create_if_slot_free(
            clinic_id=clinic.clinic_id,
            doctor_id=request.doctor_id,
            patient_id=request.patient_id,
            patient_name=request.patient_name,
            patient_phone=request.patient_phone,
            appointment_date=request.appointment_date,
            start_time=matching_slot.start_time,
            end_time=matching_slot.end_time,
            reason_for_visit=request.reason_for_visit,
            timezone=clinic.timezone,
            now=now_local,
        )

        # Log only non-PII operational metadata
        self._logger.info(
            "Appointment booked (clinic=%s, doctor=%s, appt_id=%s, date=%s, start=%s)",
            record.clinic_id,
            record.doctor_id,
            record.appointment_id,
            record.appointment_date.isoformat(),
            record.start_time,
        )
        if self._notification_scheduler is not None:
            self._notification_scheduler.schedule_for_confirmed_appointment(record)
        return record

    def get_appointment(self, clinic_id: str, appointment_id: str) -> AppointmentRecord:
        """Retrieve an appointment scoped strictly to clinic_id."""
        self._clinic_repo.get_clinic(clinic_id)
        return self._appointment_repo.get_by_id(clinic_id, appointment_id)

    def list_appointments(
        self,
        clinic_id: str,
        *,
        doctor_id: str | None = None,
        appointment_date=None,
        status: str | None = None,
        search: str | None = None,
    ) -> list[AppointmentRecord]:
        """List filtered appointments scoped strictly to clinic_id."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        return self._appointment_repo.list_for_clinic(
            clinic.clinic_id,
            doctor_id=doctor_id,
            appointment_date=appointment_date,
            status=status,
            search=search,
        )

    def update_appointment_status(
        self,
        clinic_id: str,
        appointment_id: str,
        new_status: str,
    ) -> AppointmentRecord:
        """Confirm or cancel an appointment and cancel pending notifications if cancelled."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        now_local = datetime.now(tz=ZoneInfo(clinic.timezone))
        updated = self._appointment_repo.update_status(
            clinic.clinic_id,
            appointment_id,
            status=new_status,
            now=now_local,
        )
        if new_status == "CANCELLED" and self._notification_scheduler is not None:
            self._notification_scheduler.cancel_for_appointment(
                clinic.clinic_id, updated.appointment_id
            )
        return updated

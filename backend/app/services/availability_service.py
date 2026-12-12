"""Doctor availability calculation engine respecting clinic and doctor schedules."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.core.exceptions import DoctorNotFoundError, InputValidationError
from app.schemas.appointment import AvailabilitySlot, DoctorAvailabilityResponse
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem, OperatingHoursEntry
from app.services.appointment_repository import AppointmentRepository
from app.services.clinic_repository import ClinicRepository


def _parse_hhmm(value: str) -> time:
    try:
        parts = value.strip().split(":")
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except (ValueError, IndexError) as exc:
        raise InputValidationError(f"Invalid time format '{value}'. Expected HH:MM.") from exc


def _overlaps(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    return a_start < b_end and b_start < a_end


class AvailabilityService:
    """Calculates real, conflict-free appointment slots for a clinic's doctor."""

    def __init__(
        self,
        clinic_repo: ClinicRepository,
        appointment_repo: AppointmentRepository,
    ) -> None:
        self._clinic_repo = clinic_repo
        self._appointment_repo = appointment_repo

    @staticmethod
    def _find_doctor(clinic: ClinicConfig, doctor_id: str) -> ClinicDoctorItem:
        for doc in clinic.doctors:
            if doc.doctor_id == doctor_id:
                return doc
        raise DoctorNotFoundError(doctor_id, clinic.clinic_id)

    @staticmethod
    def _find_clinic_day(
        clinic: ClinicConfig, day_name: str
    ) -> OperatingHoursEntry | None:
        for entry in clinic.operating_hours:
            if entry.day == day_name:
                return entry
        return None

    def get_doctor_availability(
        self,
        clinic_id: str,
        doctor_id: str,
        requested_date: date,
    ) -> DoctorAvailabilityResponse:
        """Compute available slots for a doctor on requested_date in clinic timezone."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        doctor = self._find_doctor(clinic, doctor_id)
        tz = ZoneInfo(clinic.timezone)
        now_local = datetime.now(tz=tz)

        if requested_date < now_local.date():
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message="Cannot book appointments for past dates.",
            )

        if (
            not doctor.working_days
            or not doctor.working_hours_start
            or not doctor.working_hours_end
            or not doctor.appointment_duration_minutes
        ):
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=False,
                available_slots=[],
                message="Doctor schedule is not configured for this clinic.",
            )

        iso_date = requested_date.isoformat()
        if iso_date in clinic.blocked_dates or iso_date in clinic.special_holidays:
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message="The clinic is closed on the selected date.",
            )

        if iso_date in doctor.blocked_dates:
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message=f"{doctor.name} is unavailable on {iso_date}.",
            )

        day_name = requested_date.strftime("%A").lower()
        if day_name in [h.strip().lower() for h in clinic.weekly_holidays]:
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message=f"The clinic is closed on {day_name.capitalize()}.",
            )

        if day_name not in doctor.working_days:
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message=f"{doctor.name} does not work on {day_name.capitalize()}.",
            )

        window_start = _parse_hhmm(doctor.working_hours_start)
        window_end = _parse_hhmm(doctor.working_hours_end)

        clinic_day = self._find_clinic_day(clinic, day_name)
        if clinic_day is not None:
            if not clinic_day.is_open:
                return DoctorAvailabilityResponse(
                    clinic_id=clinic.clinic_id,
                    doctor_id=doctor.doctor_id,
                    doctor_name=doctor.name,
                    speciality=doctor.speciality,
                    date=requested_date,
                    timezone=clinic.timezone,
                    schedule_configured=True,
                    available_slots=[],
                    message=f"The clinic is closed on {day_name.capitalize()}.",
                )
            if clinic_day.open_time:
                window_start = max(window_start, _parse_hhmm(clinic_day.open_time))
            if clinic_day.close_time:
                window_end = min(window_end, _parse_hhmm(clinic_day.close_time))

        if window_start >= window_end:
            return DoctorAvailabilityResponse(
                clinic_id=clinic.clinic_id,
                doctor_id=doctor.doctor_id,
                doctor_name=doctor.name,
                speciality=doctor.speciality,
                date=requested_date,
                timezone=clinic.timezone,
                schedule_configured=True,
                available_slots=[],
                message="No overlapping clinic and doctor working hours on this date.",
            )

        doc_break: tuple[time, time] | None = None
        if doctor.break_start and doctor.break_end:
            doc_break = (_parse_hhmm(doctor.break_start), _parse_hhmm(doctor.break_end))

        clinic_lunch: tuple[time, time] | None = None
        if clinic_day and clinic_day.lunch_break_start and clinic_day.lunch_break_end:
            clinic_lunch = (
                _parse_hhmm(clinic_day.lunch_break_start),
                _parse_hhmm(clinic_day.lunch_break_end),
            )

        existing = self._appointment_repo.list_for_doctor_on_date(
            clinic.clinic_id, doctor.doctor_id, requested_date
        )
        booked_ranges = [
            (_parse_hhmm(appt.start_time), _parse_hhmm(appt.end_time)) for appt in existing
        ]

        duration = timedelta(minutes=doctor.appointment_duration_minutes)
        cursor_dt = datetime.combine(requested_date, window_start, tzinfo=tz)
        end_dt = datetime.combine(requested_date, window_end, tzinfo=tz)

        slots: list[AvailabilitySlot] = []
        while cursor_dt + duration <= end_dt:
            slot_start = cursor_dt.time()
            slot_end = (cursor_dt + duration).time()
            cursor_dt += duration

            if requested_date == now_local.date() and slot_start <= now_local.time():
                continue
            if doc_break and _overlaps(slot_start, slot_end, doc_break[0], doc_break[1]):
                continue
            if clinic_lunch and _overlaps(slot_start, slot_end, clinic_lunch[0], clinic_lunch[1]):
                continue
            if any(_overlaps(slot_start, slot_end, b_s, b_e) for b_s, b_e in booked_ranges):
                continue

            slots.append(
                AvailabilitySlot(
                    start_time=slot_start.strftime("%H:%M"),
                    end_time=slot_end.strftime("%H:%M"),
                    is_available=True,
                )
            )

        return DoctorAvailabilityResponse(
            clinic_id=clinic.clinic_id,
            doctor_id=doctor.doctor_id,
            doctor_name=doctor.name,
            speciality=doctor.speciality,
            date=requested_date,
            timezone=clinic.timezone,
            schedule_configured=True,
            available_slots=slots,
            message=None if slots else "No available slots remaining for the selected date.",
        )

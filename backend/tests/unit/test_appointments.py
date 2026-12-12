"""Unit tests for AvailabilityService, BookingService, and double-booking prevention."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.core.exceptions import (
    AppointmentNotFoundError,
    ClinicNotFoundError,
    DoctorNotFoundError,
    ScheduleNotConfiguredError,
    SlotUnavailableError,
)
from app.schemas.appointment import AppointmentCreateRequest
from app.schemas.clinic import (
    ClinicConfig,
    ClinicDoctorItem,
    OperatingHoursEntry,
)
from app.services.appointment_repository import InMemoryAppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import InMemoryClinicRepository


def _next_monday() -> date:
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _next_sunday() -> date:
    today = date.today()
    days_ahead = (6 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _setup_services():
    clinic_a = ClinicConfig(
        clinic_id="clinic-a",
        name="Alpha Clinic",
        timezone="Asia/Kolkata",
        operating_hours=[
            OperatingHoursEntry(
                day="monday",
                is_open=True,
                open_time="09:00",
                close_time="13:00",
                lunch_break_start="12:00",
                lunch_break_end="12:30",
            ),
            OperatingHoursEntry(day="sunday", is_open=False),
        ],
        weekly_holidays=["Sunday"],
        blocked_dates=["2099-01-01"],
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-kumar",
                name="Dr. Kumar",
                speciality="General Medicine",
                working_days=["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"],
                working_hours_start="09:00",
                working_hours_end="11:00",
                break_start="10:00",
                break_end="10:20",
                appointment_duration_minutes=20,
            ),
            ClinicDoctorItem(
                doctor_id="doc-unscheduled",
                name="Dr. Unscheduled",
                speciality="Dermatology",
            ),
        ],
    )
    clinic_b = ClinicConfig(
        clinic_id="clinic-b",
        name="Beta Clinic",
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-beta",
                name="Dr. Beta",
                speciality="Dentistry",
                working_days=["monday"],
                working_hours_start="10:00",
                working_hours_end="11:00",
                appointment_duration_minutes=30,
            )
        ],
    )
    clinic_repo = InMemoryClinicRepository([clinic_a, clinic_b])
    appt_repo = InMemoryAppointmentRepository()
    knowledge = ClinicKnowledgeService(clinic_repo)
    availability = AvailabilityService(clinic_repo, appt_repo)
    booking = BookingService(clinic_repo, appt_repo, availability)
    return knowledge, availability, booking


def test_retrieve_doctors_by_speciality_and_name() -> None:
    """Verify doctor filtering by speciality and name."""
    knowledge, _, _ = _setup_services()
    by_spec = knowledge.get_doctors("clinic-a", speciality="General")
    by_name = knowledge.get_doctors("clinic-a", doctor_name="Kumar")
    assert [d.doctor_id for d in by_spec] == ["doc-kumar"]
    assert [d.doctor_id for d in by_name] == ["doc-kumar"]


def test_availability_slots_exclude_breaks_holidays_and_past_dates() -> None:
    """Verify slot generation, break exclusion, non-working days, and past dates."""
    _, availability, _ = _setup_services()
    monday = _next_monday()
    res = availability.get_doctor_availability("clinic-a", "doc-kumar", monday)

    assert res.schedule_configured is True
    slot_starts = [s.start_time for s in res.available_slots]
    # 09:00-11:00 in 20m slots excluding 10:00-10:20 break = 09:00, 09:20, 09:40, 10:20, 10:40
    assert slot_starts == ["09:00", "09:20", "09:40", "10:20", "10:40"]

    sunday_res = availability.get_doctor_availability("clinic-a", "doc-kumar", _next_sunday())
    assert sunday_res.available_slots == []

    past_res = availability.get_doctor_availability("clinic-a", "doc-kumar", date(2020, 1, 1))
    assert past_res.available_slots == []


def test_missing_clinic_invalid_doctor_cross_clinic_and_unscheduled_doctor() -> None:
    """Verify missing clinic, invalid doctor, cross-clinic doctor, and unscheduled doctor."""
    _, availability, booking = _setup_services()
    monday = _next_monday()

    with pytest.raises(ClinicNotFoundError):
        availability.get_doctor_availability("missing-clinic", "doc-kumar", monday)

    with pytest.raises(DoctorNotFoundError):
        availability.get_doctor_availability("clinic-a", "non-existent", monday)

    # Doctor from clinic-b cannot be accessed via clinic-a
    with pytest.raises(DoctorNotFoundError):
        availability.get_doctor_availability("clinic-a", "doc-beta", monday)

    unsched = availability.get_doctor_availability("clinic-a", "doc-unscheduled", monday)
    assert unsched.schedule_configured is False
    assert unsched.available_slots == []

    with pytest.raises(ScheduleNotConfiguredError):
        booking.book_appointment(
            "clinic-a",
            AppointmentCreateRequest(
                doctor_id="doc-unscheduled",
                patient_name="Arun",
                patient_phone="+919876543210",
                appointment_date=monday,
                start_time="09:00",
            ),
        )


def test_booking_excludes_booked_slot_prevents_double_booking_and_isolates_tenants() -> None:
    """Verify booking, slot exclusion, duplicate rejection, and clinic isolation."""
    _, availability, booking = _setup_services()
    monday = _next_monday()

    req = AppointmentCreateRequest(
        doctor_id="doc-kumar",
        patient_name="Arun",
        patient_phone="+91 9876543210",
        appointment_date=monday,
        start_time="09:00",
        reason_for_visit="General checkup",
    )
    record = booking.book_appointment("clinic-a", req)
    assert record.appointment_status == "CONFIRMED"
    assert record.start_time == "09:00"
    assert record.end_time == "09:20"

    # Slot is now excluded
    after = availability.get_doctor_availability("clinic-a", "doc-kumar", monday)
    assert "09:00" not in [s.start_time for s in after.available_slots]

    # Duplicate booking rejected
    with pytest.raises(SlotUnavailableError):
        booking.book_appointment("clinic-a", req)

    # Clinic B cannot retrieve Clinic A's appointment
    with pytest.raises(AppointmentNotFoundError):
        booking.get_appointment("clinic-b", record.appointment_id)


def test_simultaneous_double_booking_prevented() -> None:
    """Verify concurrent threads cannot double-book the exact same slot."""
    _, _, booking = _setup_services()
    monday = _next_monday()

    def attempt(idx: int) -> str:
        req = AppointmentCreateRequest(
            doctor_id="doc-kumar",
            patient_name=f"Patient {idx}",
            patient_phone="9876543210",
            appointment_date=monday,
            start_time="09:20",
        )
        rec = booking.book_appointment("clinic-a", req)
        return rec.appointment_id

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(attempt, i) for i in range(6)]
        successes = []
        conflicts = 0
        for fut in futures:
            try:
                successes.append(fut.result())
            except SlotUnavailableError:
                conflicts += 1

    assert len(successes) == 1
    assert conflicts == 5


def test_invalid_patient_details_rejected() -> None:
    """Verify Pydantic validation rejects invalid patient name or phone."""
    with pytest.raises(ValidationError):
        AppointmentCreateRequest(
            doctor_id="doc-kumar",
            patient_name=" ",
            patient_phone="9876543210",
            appointment_date=_next_monday(),
            start_time="09:00",
        )
    with pytest.raises(ValidationError):
        AppointmentCreateRequest(
            doctor_id="doc-kumar",
            patient_name="Arun",
            patient_phone="123",
            appointment_date=_next_monday(),
            start_time="09:00",
        )

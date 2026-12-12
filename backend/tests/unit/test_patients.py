"""Unit tests for PatientService, phone normalization, privacy, and Phase 5 linking."""

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import PatientNotFoundError, PatientVerificationError
from app.schemas.appointment import AppointmentCreateRequest
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem, OperatingHoursEntry
from app.schemas.patient import PatientCreateRequest, PatientUpdateRequest
from app.services.appointment_repository import InMemoryAppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.patient_repository import InMemoryPatientRepository
from app.services.patient_service import PatientService


def _next_monday() -> date:
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _setup():
    clinic_a = ClinicConfig(
        clinic_id="clinic-a",
        name="Alpha Clinic",
        operating_hours=[
            OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="13:00")
        ],
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-1",
                name="Dr. Kumar",
                speciality="General",
                working_days=["monday"],
                working_hours_start="09:00",
                working_hours_end="12:00",
                appointment_duration_minutes=30,
            )
        ],
    )
    clinic_b = ClinicConfig(clinic_id="clinic-b", name="Beta Clinic")
    clinic_repo = InMemoryClinicRepository([clinic_a, clinic_b])
    appt_repo = InMemoryAppointmentRepository()
    patient_repo = InMemoryPatientRepository()
    avail = AvailabilityService(clinic_repo, appt_repo)
    booking = BookingService(clinic_repo, appt_repo, avail, patient_repo=patient_repo)
    patient_svc = PatientService(clinic_repo, patient_repo, appt_repo)
    return patient_svc, booking, appt_repo


def test_registration_normalization_and_duplicate_prevention() -> None:
    """Verify Indian phone normalization, duplicate prevention, and cross-clinic separation."""
    svc, _, _ = _setup()

    r1 = svc.register_patient(
        "clinic-a",
        PatientCreateRequest(patient_name="Arun Kumar", phone_number="9876543210"),
    )
    assert r1.status == "CREATED"
    assert r1.patient.masked_phone.endswith("3210")

    # Different formatting of same Indian number in same clinic returns EXISTING
    r2 = svc.register_patient(
        "clinic-a",
        PatientCreateRequest(patient_name="Arun K", phone_number="+91 98765-43210"),
    )
    assert r2.status == "EXISTING"
    assert r2.patient.patient_id == r1.patient.patient_id

    # Same phone in Clinic B creates a separate Clinic B profile
    r3 = svc.register_patient(
        "clinic-b",
        PatientCreateRequest(patient_name="Arun Kumar", phone_number="09876543210"),
    )
    assert r3.status == "CREATED"
    assert r3.patient.patient_id != r1.patient.patient_id


def test_invalid_phone_numbers_rejected() -> None:
    """Verify invalid phone numbers fail Pydantic validation."""
    for bad in ("123", "1234567890", "abcdefghij"):
        with pytest.raises(ValidationError):
            PatientCreateRequest(patient_name="Arun", phone_number=bad)


def test_search_update_unknown_and_tenant_isolation() -> None:
    """Verify search by ID/phone/name, verified updates, unknown 404, and tenant isolation."""
    svc, _, _ = _setup()
    reg = svc.register_patient(
        "clinic-a",
        PatientCreateRequest(patient_name="Meena Sundaram", phone_number="9876501234"),
    )
    pid = reg.patient.patient_id

    assert len(svc.search_patients("clinic-a", patient_id=pid)) == 1
    assert len(svc.search_patients("clinic-a", phone_number="09876501234")) == 1
    assert len(svc.search_patients("clinic-a", patient_name="meena")) == 1
    assert len(svc.search_patients("clinic-b", phone_number="9876501234")) == 0

    # Unverified profile/update access blocked
    with pytest.raises(PatientVerificationError):
        svc.get_patient_profile("clinic-a", pid, verified=False)
    with pytest.raises(PatientVerificationError):
        svc.update_patient_profile("clinic-a", pid, PatientUpdateRequest(email="m@example.com"), verified=False)

    # Verified update succeeds
    updated = svc.update_patient_profile(
        "clinic-a",
        pid,
        PatientUpdateRequest(email="meena@example.com"),
        verified=True,
    )
    assert updated.email == "meena@example.com"

    # Cross-clinic & unknown patient raise PatientNotFoundError
    with pytest.raises(PatientNotFoundError):
        svc.get_patient_profile("clinic-b", pid, verified=True)
    with pytest.raises(PatientNotFoundError):
        svc.get_patient_profile("clinic-a", "pat_missing", verified=True)


def test_appointment_linking_upcoming_history_and_legacy_phase5_compat() -> None:
    """Verify linking bookings to patient_id, upcoming/history filtering, and Phase 5 compat."""
    svc, booking, _ = _setup()
    monday = _next_monday()

    # Existing Phase 5 booking WITHOUT patient_id remains valid and readable
    legacy = booking.book_appointment(
        "clinic-a",
        AppointmentCreateRequest(
            doctor_id="doc-1",
            patient_name="Walkin Caller",
            patient_phone="9876540000",
            appointment_date=monday,
            start_time="09:00",
        ),
    )
    assert legacy.patient_id is None
    assert booking.get_appointment("clinic-a", legacy.appointment_id).patient_id is None

    # Registered patient booking WITH patient_id
    reg = svc.register_patient(
        "clinic-a",
        PatientCreateRequest(patient_name="Karthik", phone_number="9876543211"),
    )
    pid = reg.patient.patient_id

    linked = booking.book_appointment(
        "clinic-a",
        AppointmentCreateRequest(
            doctor_id="doc-1",
            patient_id=pid,
            patient_name="Karthik",
            patient_phone="+919876543211",
            appointment_date=monday,
            start_time="09:30",
        ),
    )
    assert linked.patient_id == pid

    with pytest.raises(PatientVerificationError):
        svc.get_patient_appointments("clinic-a", pid, category="upcoming", verified=False)

    upcoming = svc.get_patient_appointments("clinic-a", pid, category="upcoming", verified=True)
    history = svc.get_patient_appointments("clinic-a", pid, category="history", verified=True)
    assert len(upcoming.appointments) == 1
    assert upcoming.appointments[0].appointment_id == linked.appointment_id
    assert len(history.appointments) == 0


def test_missing_database_configuration_detected() -> None:
    """Verify Settings.is_database_configured accurately reports missing vs present DB config."""
    no_db = Settings(_env_file=None, DATABASE_URL=None, SUPABASE_URL=None, SUPABASE_SERVICE_ROLE_KEY=None)
    assert no_db.is_database_configured is False

    with_db = Settings(_env_file=None, DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db")
    assert with_db.is_database_configured is True

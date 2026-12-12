"""Pydantic schemas for doctor availability and appointment booking."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

AppointmentStatus = Literal[
    "PENDING",
    "CONFIRMED",
    "CANCELLED",
    "COMPLETED",
    "NO_SHOW",
]


class AvailabilitySlot(BaseModel):
    """Single bookable time slot for a doctor."""

    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    end_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    is_available: bool = True


class DoctorAvailabilityResponse(BaseModel):
    """Response for a doctor's availability on a specific date."""

    clinic_id: str
    doctor_id: str
    doctor_name: str
    speciality: str
    date: date
    timezone: str
    schedule_configured: bool
    available_slots: list[AvailabilitySlot] = Field(default_factory=list)
    message: str | None = None


class AppointmentCreateRequest(BaseModel):
    """Validated request payload to book an appointment."""

    doctor_id: str = Field(..., min_length=1, max_length=64)
    patient_id: str | None = Field(default=None, min_length=1, max_length=64)
    patient_name: str = Field(..., min_length=2, max_length=120)
    patient_phone: str = Field(
        ...,
        min_length=7,
        max_length=20,
        pattern=r"^\+?[0-9\s-]{7,20}$",
    )
    appointment_date: date
    start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    reason_for_visit: str | None = Field(default=None, max_length=300)

    @field_validator("patient_name")
    @classmethod
    def validate_patient_name(cls, value: str) -> str:
        """Ensure patient name is not blank whitespace."""
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("patient_name must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("patient_phone")
    @classmethod
    def validate_patient_phone(cls, value: str) -> str:
        """Ensure patient phone contains at least 7 digits."""
        digits = [ch for ch in value if ch.isdigit()]
        if len(digits) < 7:
            raise ValueError("patient_phone must contain at least 7 digits.")
        return value.strip()


class AppointmentRecord(BaseModel):
    """Stored appointment record returned by booking and retrieval APIs."""

    appointment_id: str
    clinic_id: str
    doctor_id: str
    patient_id: str | None = None
    patient_name: str
    patient_phone: str
    appointment_date: date
    start_time: str
    end_time: str
    appointment_status: AppointmentStatus
    reason_for_visit: str | None = None
    timezone: str
    created_at: datetime
    updated_at: datetime

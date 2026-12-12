"""Pydantic schemas for clinic-scoped administrative patient management."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.appointment import AppointmentRecord
from app.utils.phone import normalize_phone_number

PatientStatus = Literal["ACTIVE", "INACTIVE"]
PatientGender = Literal["female", "male", "other", "prefer_not_to_say"]


class PatientCreateRequest(BaseModel):
    """Validated request payload for registering a patient in a clinic."""

    patient_name: str = Field(..., min_length=2, max_length=120)
    phone_number: str = Field(..., min_length=7, max_length=24)
    email: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    gender: PatientGender | None = None

    @field_validator("patient_name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Ensure patient name is not blank whitespace."""
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("patient_name must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_and_normalize_phone(cls, value: str) -> str:
        """Normalize and validate Indian/E.164 phone numbers."""
        return normalize_phone_number(value)


class PatientUpdateRequest(BaseModel):
    """Permitted fields for updating a clinic patient profile."""

    patient_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone_number: str | None = Field(default=None, min_length=7, max_length=24)
    email: str | None = Field(default=None, max_length=160)
    date_of_birth: date | None = None
    gender: PatientGender | None = None

    @field_validator("patient_name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("patient_name must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_phone_number(value)


class PatientRecord(BaseModel):
    """Clinic-scoped administrative patient profile."""

    patient_id: str
    clinic_id: str
    patient_name: str
    phone_number: str
    email: str | None = None
    date_of_birth: date | None = None
    gender: PatientGender | None = None
    patient_status: PatientStatus = "ACTIVE"
    created_at: datetime
    updated_at: datetime


class PatientSearchResult(BaseModel):
    """Minimal privacy-safe patient summary returned in search results."""

    patient_id: str
    clinic_id: str
    patient_name: str
    masked_phone: str
    patient_status: PatientStatus


class PatientRegistrationResponse(BaseModel):
    """Response returned when registering a patient (new or existing match)."""

    status: Literal["CREATED", "EXISTING"]
    patient: PatientSearchResult


class PatientAppointmentsResponse(BaseModel):
    """Patient appointment history or upcoming appointments."""

    clinic_id: str
    patient_id: str
    category: Literal["upcoming", "history", "all"]
    appointments: list[AppointmentRecord] = Field(default_factory=list)

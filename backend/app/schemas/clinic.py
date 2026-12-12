"""Pydantic schemas for multi-clinic configuration and knowledge retrieval."""

from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

DayOfWeek = Literal[
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


class OperatingHoursEntry(BaseModel):
    """Daily clinic operating schedule."""

    day: DayOfWeek
    is_open: bool = True
    open_time: str | None = Field(default=None, max_length=32)
    close_time: str | None = Field(default=None, max_length=32)
    lunch_break_start: str | None = Field(default=None, max_length=32)
    lunch_break_end: str | None = Field(default=None, max_length=32)


class ClinicServiceItem(BaseModel):
    """Administrative description of a clinic service."""

    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    speciality: str = Field(..., min_length=1, max_length=120)
    consultation_fee: str | None = Field(default=None, max_length=64)
    additional_info: str | None = Field(default=None, max_length=500)
    is_offered: bool = True


class ClinicDoctorItem(BaseModel):
    """Doctor profile with optional configurable schedule for availability calculation."""

    doctor_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    speciality: str = Field(..., min_length=1, max_length=120)
    qualification: str | None = Field(default=None, max_length=160)
    experience: str | None = Field(default=None, max_length=80)
    languages_spoken: list[str] = Field(default_factory=list)
    consultation_fee: str | None = Field(default=None, max_length=64)
    description: str | None = Field(default=None, max_length=500)

    # Phase 5 schedule configuration (all optional for backward compatibility)
    working_days: list[DayOfWeek] = Field(default_factory=list)
    working_hours_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    working_hours_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    break_start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    break_end: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    appointment_duration_minutes: int | None = Field(default=None, ge=5, le=240)
    blocked_dates: list[str] = Field(default_factory=list)


class ReceptionistPersonalityConfig(BaseModel):
    """Configurable per-clinic AI receptionist personality."""

    receptionist_name: str | None = Field(default=None, max_length=64)
    tone_traits: list[str] = Field(
        default_factory=lambda: [
            "friendly",
            "professional",
            "polite",
            "calm",
            "patient",
            "helpful",
            "natural",
        ]
    )
    greeting_style: str | None = Field(default=None, max_length=240)
    supported_languages: list[Literal["ta", "ta-en", "en"]] = Field(
        default_factory=lambda: ["ta", "ta-en", "en"]
    )
    ask_one_question_at_a_time: bool = True
    avoid_repetitive_greetings: bool = True


class ClinicConfig(BaseModel):
    """Complete isolated configuration for a single clinic tenant."""

    clinic_id: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=800)
    clinic_type: str = Field(default="Multi-speciality Clinic", max_length=120)
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    contact_phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    website: str | None = Field(default=None, max_length=200)

    operating_hours: list[OperatingHoursEntry] = Field(default_factory=list)
    weekly_holidays: list[str] = Field(default_factory=list)
    special_holidays: list[str] = Field(default_factory=list)
    blocked_dates: list[str] = Field(default_factory=list)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    emergency_contact: str | None = Field(default=None, max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_clinic_timezone(cls, value: str) -> str:
        """Ensure clinic timezone is a valid IANA timezone."""
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{value}'") from exc
        return value

    services: list[ClinicServiceItem] = Field(default_factory=list)
    doctors: list[ClinicDoctorItem] = Field(default_factory=list)
    personality: ReceptionistPersonalityConfig = Field(
        default_factory=ReceptionistPersonalityConfig
    )


class ClinicProfileResponse(BaseModel):
    """Public/staff profile summary for a clinic."""

    clinic_id: str
    name: str
    description: str
    clinic_type: str
    address: str | None = None
    city: str | None = None
    state: str | None = None
    country: str | None = None
    contact_phone: str | None = None
    email: str | None = None
    website: str | None = None
    operating_hours: list[OperatingHoursEntry] = Field(default_factory=list)
    weekly_holidays: list[str] = Field(default_factory=list)
    special_holidays: list[str] = Field(default_factory=list)
    emergency_contact: str | None = None
    personality: ReceptionistPersonalityConfig


class ClinicKnowledgeQueryRequest(BaseModel):
    """Request payload for deterministic clinic knowledge retrieval."""

    query: str = Field(..., min_length=1, max_length=500)


class ClinicKnowledgeQueryResponse(BaseModel):
    """Structured deterministic knowledge response for a clinic query."""

    clinic_id: str
    query: str
    matched_topics: list[str] = Field(default_factory=list)
    facts: dict[str, object] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    has_verified_data: bool

"""Pydantic schemas for notification scheduling, templates, and clinic settings."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

NotificationType = Literal[
    "APPOINTMENT_CONFIRMATION",
    "APPOINTMENT_REMINDER_24H",
    "APPOINTMENT_REMINDER_2H",
    "APPOINTMENT_CANCELLED",
]

NotificationStatus = Literal[
    "PENDING",
    "PROCESSING",
    "SENT",
    "FAILED",
    "CANCELLED",
]

NotificationChannel = Literal["mock", "sms", "whatsapp"]
TemplateLanguage = Literal["en", "ta", "ta-en"]


class NotificationRecord(BaseModel):
    """Persistent scheduled notification job record."""

    notification_id: str
    clinic_id: str
    patient_id: str | None = None
    appointment_id: str
    notification_type: NotificationType
    channel: NotificationChannel
    recipient: str
    message: str
    scheduled_at: datetime
    sent_at: datetime | None = None
    status: NotificationStatus = "PENDING"
    retry_count: int = 0
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class ClinicNotificationSettings(BaseModel):
    """Per-clinic notification & reminder configuration."""

    clinic_id: str
    confirmations_enabled: bool = True
    reminder_24h_enabled: bool = True
    reminder_2h_enabled: bool = True
    timezone: str = "Asia/Kolkata"
    channel: NotificationChannel = "mock"
    max_retries: int = Field(default=3, ge=0, le=10)
    template_language: TemplateLanguage = "en"
    templates: dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{value}'") from exc
        return value


class ClinicNotificationSettingsUpdate(BaseModel):
    """Permitted fields for updating a clinic's notification settings."""

    confirmations_enabled: bool | None = None
    reminder_24h_enabled: bool | None = None
    reminder_2h_enabled: bool | None = None
    timezone: str | None = None
    channel: NotificationChannel | None = None
    max_retries: int | None = Field(default=None, ge=0, le=10)
    template_language: TemplateLanguage | None = None
    templates: dict[str, str] | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{value}'") from exc
        return value

"""Pydantic schemas for Exotel telephony settings, call sessions, and webhooks."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.utils.phone import normalize_phone_number

CallDirection = Literal["INBOUND", "OUTBOUND"]
CallStatus = Literal[
    "INITIATED",
    "RINGING",
    "IN_PROGRESS",
    "COMPLETED",
    "FAILED",
    "BUSY",
    "NO_ANSWER",
    "CANCELLED",
]
TransferStatus = Literal["NONE", "REQUESTED", "INITIATED", "COMPLETED", "FAILED"]
OutboundPurpose = Literal["confirmation", "reminder", "callback", "followup"]


class ClinicTelephonySettings(BaseModel):
    """Per-clinic Exotel telephony configuration."""

    clinic_id: str
    exotel_account_ref: str | None = None
    exotel_phone_number: str = Field(..., min_length=7, max_length=24)
    enabled: bool = True
    inbound_enabled: bool = True
    outbound_enabled: bool = False
    staff_transfer_number: str | None = Field(default=None, max_length=24)
    timezone: str = "Asia/Kolkata"
    business_hours: str | None = Field(default=None, max_length=200)
    after_hours_message: str | None = Field(default=None, max_length=400)
    recording_enabled: bool = False
    created_at: datetime
    updated_at: datetime


class ClinicTelephonySettingsUpdate(BaseModel):
    """Request payload for configuring clinic telephony settings."""

    exotel_account_ref: str | None = Field(default=None, max_length=120)
    exotel_phone_number: str = Field(..., min_length=7, max_length=24)
    enabled: bool = True
    inbound_enabled: bool = True
    outbound_enabled: bool = False
    staff_transfer_number: str | None = Field(default=None, max_length=24)
    timezone: str = "Asia/Kolkata"
    business_hours: str | None = Field(default=None, max_length=200)
    after_hours_message: str | None = Field(default=None, max_length=400)
    recording_enabled: bool = False


class CallSessionRecord(BaseModel):
    """Persistent call session metadata (no recordings or raw transcripts stored)."""

    call_id: str
    clinic_id: str
    exotel_call_sid: str
    caller_number: str
    destination_number: str
    call_direction: CallDirection
    call_status: CallStatus
    session_id: str
    started_at: datetime
    answered_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    transfer_status: TransferStatus = "NONE"
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class CallHistoryItem(BaseModel):
    """Privacy-safe call summary returned to clinic frontend."""

    call_id: str
    clinic_id: str
    exotel_call_sid: str
    masked_caller_number: str
    destination_number: str
    call_direction: CallDirection
    call_status: CallStatus
    duration_seconds: int | None = None
    transfer_status: TransferStatus
    last_error: str | None = None
    started_at: datetime


class OutboundCallRequest(BaseModel):
    """Validated request to initiate a consented outbound call."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    to_number: str = Field(..., min_length=7, max_length=24)
    purpose: OutboundPurpose
    consent_verified: bool
    dnd_checked: bool
    appointment_id: str | None = Field(default=None, max_length=64)

    @field_validator("to_number")
    @classmethod
    def validate_to_number(cls, value: str) -> str:
        return normalize_phone_number(value)


class TransferCallRequest(BaseModel):
    """Validated request to transfer an active call to clinic staff."""

    clinic_id: str = Field(..., min_length=1, max_length=64)
    call_id: str = Field(..., min_length=1, max_length=64)


class InboundWebhookResponse(BaseModel):
    """Response returned to Exotel / orchestrator for an inbound call."""

    call_id: str
    clinic_id: str
    session_id: str
    greeting_text: str
    stream_ws_url: str | None = None
    deduplicated: bool = False

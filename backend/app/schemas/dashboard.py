"""Pydantic schemas for Clinic Admin Dashboard endpoints."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.appointment import AppointmentRecord
from app.schemas.patient import PatientSearchResult
from app.schemas.telephony import CallHistoryItem


class DashboardActivityPoint(BaseModel):
    """Single day activity summary for overview charts."""

    date: str
    appointments: int
    calls: int


class DashboardOverviewResponse(BaseModel):
    """Clinic-scoped dashboard metrics and recent activity."""

    clinic_id: str
    clinic_name: str
    timezone: str
    total_patients: int
    todays_appointments: int
    upcoming_appointments: int
    completed_appointments: int
    cancelled_appointments: int
    total_ai_calls: int
    successful_ai_calls: int
    transferred_calls: int
    failed_calls: int
    pending_notifications: int
    todays_schedule: list[AppointmentRecord] = Field(default_factory=list)
    upcoming_schedule: list[AppointmentRecord] = Field(default_factory=list)
    recent_calls: list[CallHistoryItem] = Field(default_factory=list)
    recent_patients: list[PatientSearchResult] = Field(default_factory=list)
    activity_series: list[DashboardActivityPoint] = Field(default_factory=list)


class PaginatedAppointmentsResponse(BaseModel):
    """Paginated appointment list for clinic management."""

    total: int
    limit: int
    offset: int
    items: list[AppointmentRecord] = Field(default_factory=list)


class AppointmentStatusUpdateRequest(BaseModel):
    """Request to confirm or cancel an appointment."""

    status: Literal["CONFIRMED", "CANCELLED"]


class TelephonyStatusResponse(BaseModel):
    """Privacy-safe masked telephony configuration status (never exposes secrets)."""

    clinic_id: str
    exotel_configured: bool
    subdomain: str
    masked_account_sid: str | None = None
    webhook_configured: bool
    exotel_phone_number: str | None = None
    enabled: bool
    inbound_enabled: bool
    outbound_enabled: bool
    staff_transfer_configured: bool
    recording_enabled: bool


class AuthMeResponse(BaseModel):
    """Current authenticated staff/owner identity."""

    user_id: str
    role: str
    clinic_ids: list[str]

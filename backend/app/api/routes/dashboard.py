"""Clinic Admin Dashboard aggregation, paginated appointments, and masked telephony status routes."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    get_app_settings,
    get_booking_service,
    get_call_session_repository,
    get_clinic_repository,
    get_notification_repository,
    get_patient_service,
    get_telephony_service,
)
from app.auth.rbac import AuthenticatedUser, authenticate_request, require_clinic_role
from app.core.config import Settings
from app.schemas.appointment import AppointmentRecord
from app.schemas.dashboard import (
    AppointmentStatusUpdateRequest,
    AuthMeResponse,
    DashboardActivityPoint,
    DashboardOverviewResponse,
    PaginatedAppointmentsResponse,
    TelephonyStatusResponse,
)
from app.services.booking_service import BookingService
from app.services.call_session_repository import CallSessionRepository
from app.services.clinic_repository import ClinicRepository
from app.services.notification_repository import NotificationRepository
from app.services.patient_service import PatientService
from app.services.telephony_service import TelephonyService

router = APIRouter(tags=["Dashboard"])

_STAFF_ROLES = ("owner", "admin", "receptionist")


@router.get("/auth/me", response_model=AuthMeResponse, summary="Get authenticated user context")
def get_auth_me(user: AuthenticatedUser = Depends(authenticate_request)) -> AuthMeResponse:
    """Return current user ID, role, and authorized clinic IDs."""
    return AuthMeResponse(
        user_id=user.user_id,
        role=user.role,
        clinic_ids=list(user.clinic_ids),
    )


@router.get(
    "/clinics/{clinic_id}/dashboard/overview",
    response_model=DashboardOverviewResponse,
    summary="Get clinic dashboard metrics and recent activity",
    dependencies=[Depends(require_clinic_role(_STAFF_ROLES))],
)
def get_dashboard_overview(
    clinic_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    booking_service: BookingService = Depends(get_booking_service),
    patient_service: PatientService = Depends(get_patient_service),
    telephony_service: TelephonyService = Depends(get_telephony_service),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> DashboardOverviewResponse:
    """Compute clinic-scoped overview metrics, today's schedule, recent calls, and 7-day chart."""
    clinic = clinic_repo.get_clinic(clinic_id)
    tz = ZoneInfo(clinic.timezone)
    today = datetime.now(tz=tz).date()

    all_appts = booking_service.list_appointments(clinic.clinic_id)
    all_patients = patient_service.search_patients(clinic.clinic_id)
    all_calls = telephony_service.list_call_history(clinic.clinic_id)
    pending_notifs = notif_repo.list_for_clinic(clinic.clinic_id, status="PENDING")

    todays_list = [a for a in all_appts if a.appointment_date == today]
    upcoming_list = [
        a
        for a in all_appts
        if a.appointment_date >= today and a.appointment_status in ("PENDING", "CONFIRMED")
    ]
    completed_count = sum(1 for a in all_appts if a.appointment_status == "COMPLETED")
    cancelled_count = sum(1 for a in all_appts if a.appointment_status == "CANCELLED")

    successful_calls = sum(
        1 for c in all_calls if c.call_status == "COMPLETED" and c.transfer_status == "NONE"
    )
    transferred_calls = sum(
        1 for c in all_calls if c.transfer_status in ("INITIATED", "COMPLETED")
    )
    failed_calls = sum(
        1 for c in all_calls if c.call_status in ("FAILED", "BUSY", "NO_ANSWER")
    )

    activity_series: list[DashboardActivityPoint] = []
    for offset in range(6, -1, -1):
        day_d = today - timedelta(days=offset)
        day_iso = day_d.isoformat()
        appt_cnt = sum(1 for a in all_appts if a.appointment_date == day_d)
        call_cnt = sum(
            1 for c in all_calls if c.started_at.astimezone(tz).date() == day_d
        )
        activity_series.append(
            DashboardActivityPoint(date=day_iso, appointments=appt_cnt, calls=call_cnt)
        )

    return DashboardOverviewResponse(
        clinic_id=clinic.clinic_id,
        clinic_name=clinic.name,
        timezone=clinic.timezone,
        total_patients=len(all_patients),
        todays_appointments=len(todays_list),
        upcoming_appointments=len(upcoming_list),
        completed_appointments=completed_count,
        cancelled_appointments=cancelled_count,
        total_ai_calls=len(all_calls),
        successful_ai_calls=successful_calls,
        transferred_calls=transferred_calls,
        failed_calls=failed_calls,
        pending_notifications=len(pending_notifs),
        todays_schedule=todays_list[:10],
        upcoming_schedule=upcoming_list[:10],
        recent_calls=all_calls[:10],
        recent_patients=all_patients[:10],
        activity_series=activity_series,
    )


@router.get(
    "/clinics/{clinic_id}/appointments",
    response_model=PaginatedAppointmentsResponse,
    summary="List paginated and filtered clinic appointments",
    dependencies=[Depends(require_clinic_role(_STAFF_ROLES))],
)
def list_clinic_appointments(
    clinic_id: str,
    doctor_id: str | None = Query(default=None, max_length=64),
    appointment_date: date | None = Query(default=None, alias="date"),
    status: str | None = Query(default=None, max_length=32),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    booking_service: BookingService = Depends(get_booking_service),
) -> PaginatedAppointmentsResponse:
    """Return paginated, searchable appointments for clinic_id."""
    filtered = booking_service.list_appointments(
        clinic_id,
        doctor_id=doctor_id,
        appointment_date=appointment_date,
        status=status,
        search=search,
    )
    page = filtered[offset : offset + limit]
    return PaginatedAppointmentsResponse(
        total=len(filtered),
        limit=limit,
        offset=offset,
        items=page,
    )


@router.patch(
    "/clinics/{clinic_id}/appointments/{appointment_id}/status",
    response_model=AppointmentRecord,
    summary="Confirm or cancel an appointment",
    dependencies=[Depends(require_clinic_role(_STAFF_ROLES))],
)
def update_appointment_status(
    clinic_id: str,
    appointment_id: str,
    payload: AppointmentStatusUpdateRequest,
    booking_service: BookingService = Depends(get_booking_service),
) -> AppointmentRecord:
    """Update appointment status and cancel pending notifications when cancelled."""
    return booking_service.update_appointment_status(
        clinic_id, appointment_id, payload.status
    )


@router.get(
    "/clinics/{clinic_id}/telephony/status",
    response_model=TelephonyStatusResponse,
    summary="Get masked clinic telephony configuration status",
    dependencies=[Depends(require_clinic_role(_STAFF_ROLES))],
)
def get_telephony_status(
    clinic_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    call_repo: CallSessionRepository = Depends(get_call_session_repository),
    settings: Settings = Depends(get_app_settings),
) -> TelephonyStatusResponse:
    """Return masked Exotel configuration status without exposing any secrets."""
    clinic = clinic_repo.get_clinic(clinic_id)
    tel = call_repo.get_settings(clinic.clinic_id)

    sid = (settings.EXOTEL_ACCOUNT_SID or "").strip()
    masked_sid = f"{sid[:2]}***{sid[-2:]}" if len(sid) >= 4 else ("***" if sid else None)
    exotel_configured = bool(
        sid and settings.EXOTEL_API_KEY and settings.EXOTEL_API_TOKEN
    )
    webhook_configured = bool(
        (settings.EXOTEL_WEBHOOK_BASE_URL or "").strip()
        and settings.EXOTEL_WEBHOOK_SECRET
    )

    return TelephonyStatusResponse(
        clinic_id=clinic.clinic_id,
        exotel_configured=exotel_configured,
        subdomain=settings.EXOTEL_SUBDOMAIN,
        masked_account_sid=masked_sid,
        webhook_configured=webhook_configured,
        exotel_phone_number=tel.exotel_phone_number if tel else settings.EXOTEL_PHONE_NUMBER,
        enabled=tel.enabled if tel else False,
        inbound_enabled=tel.inbound_enabled if tel else False,
        outbound_enabled=tel.outbound_enabled if tel else False,
        staff_transfer_configured=bool(tel and tel.staff_transfer_number),
        recording_enabled=tel.recording_enabled if tel else False,
    )

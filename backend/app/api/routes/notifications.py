"""Clinic-scoped notification history, settings, and retry API routes."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_clinic_repository, get_notification_repository
from app.auth.tts_guard import verify_tts_access
from app.schemas.notification import (
    ClinicNotificationSettings,
    ClinicNotificationSettingsUpdate,
    NotificationRecord,
    NotificationStatus,
)
from app.services.clinic_repository import ClinicRepository
from app.services.notification_repository import NotificationRepository

router = APIRouter(
    prefix="/clinics",
    tags=["Notifications"],
    dependencies=[Depends(verify_tts_access)],
)


@router.get(
    "/{clinic_id}/notifications",
    response_model=list[NotificationRecord],
    summary="List notifications for a clinic",
)
def list_clinic_notifications(
    clinic_id: str,
    status_filter: NotificationStatus | None = Query(default=None, alias="status"),
    appointment_id: str | None = Query(default=None, max_length=64),
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> list[NotificationRecord]:
    """Return notification history scoped strictly to clinic_id."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return notif_repo.list_for_clinic(
        clinic.clinic_id,
        status=status_filter,
        appointment_id=appointment_id,
    )


@router.get(
    "/{clinic_id}/notifications/{notification_id}",
    response_model=NotificationRecord,
    summary="Get a single notification by ID within a clinic",
)
def get_clinic_notification(
    clinic_id: str,
    notification_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationRecord:
    """Return notification details scoped strictly to clinic_id."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return notif_repo.get_by_id(clinic.clinic_id, notification_id)


@router.post(
    "/{clinic_id}/notifications/{notification_id}/retry",
    response_model=NotificationRecord,
    summary="Requeue a failed or cancelled notification for retry",
)
def retry_clinic_notification(
    clinic_id: str,
    notification_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationRecord:
    """Authorized administrative retry for a failed/cancelled notification."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return notif_repo.requeue_for_retry(
        clinic.clinic_id,
        notification_id,
        datetime.now(tz=timezone.utc),
    )


@router.get(
    "/{clinic_id}/notification-settings",
    response_model=ClinicNotificationSettings,
    summary="Get clinic notification settings",
)
def get_clinic_notification_settings(
    clinic_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> ClinicNotificationSettings:
    """Return notification settings for a single clinic."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return notif_repo.get_settings(clinic.clinic_id, default_timezone=clinic.timezone)


@router.patch(
    "/{clinic_id}/notification-settings",
    response_model=ClinicNotificationSettings,
    summary="Update clinic notification settings",
)
def update_clinic_notification_settings(
    clinic_id: str,
    payload: ClinicNotificationSettingsUpdate,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> ClinicNotificationSettings:
    """Update notification settings for a single isolated clinic."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return notif_repo.update_settings(
        clinic.clinic_id,
        payload,
        default_timezone=clinic.timezone,
    )

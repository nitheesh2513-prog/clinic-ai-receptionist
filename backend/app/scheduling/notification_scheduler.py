"""Notification scheduling service for confirmed clinic appointments."""

import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.logging import get_logger
from app.notifications.templates import render_notification_message
from app.schemas.appointment import AppointmentRecord
from app.schemas.notification import NotificationRecord, NotificationType
from app.services.clinic_repository import ClinicRepository
from app.services.notification_repository import NotificationRepository


class NotificationSchedulerService:
    """Schedules confirmation and reminder jobs after an appointment is confirmed."""

    def __init__(
        self,
        clinic_repo: ClinicRepository,
        notification_repo: NotificationRepository,
    ) -> None:
        self._clinic_repo = clinic_repo
        self._notification_repo = notification_repo
        self._logger = get_logger("app.scheduling.notifications")

    def schedule_for_confirmed_appointment(
        self,
        appointment: AppointmentRecord,
        *,
        patient_opt_out: bool = False,
        now: datetime | None = None,
    ) -> list[NotificationRecord]:
        """Create confirmation and future reminder jobs idempotently."""
        if appointment.appointment_status != "CONFIRMED":
            return []

        if patient_opt_out:
            self._logger.info(
                "Skipping notifications due to patient opt-out (clinic=%s, appt=%s)",
                appointment.clinic_id,
                appointment.appointment_id,
            )
            return []

        if not appointment.patient_phone or not appointment.patient_phone.strip():
            self._logger.warning(
                "Skipping notifications: missing recipient phone (clinic=%s, appt=%s)",
                appointment.clinic_id,
                appointment.appointment_id,
            )
            return []

        clinic = self._clinic_repo.get_clinic(appointment.clinic_id)
        settings = self._notification_repo.get_settings(
            clinic.clinic_id, default_timezone=clinic.timezone
        )

        doctor_name = next(
            (d.name for d in clinic.doctors if d.doctor_id == appointment.doctor_id),
            "our doctor",
        )

        tz = ZoneInfo(settings.timezone)
        start_t = time.fromisoformat(appointment.start_time)
        appt_local = datetime.combine(appointment.appointment_date, start_t, tzinfo=tz)
        appt_utc = appt_local.astimezone(timezone.utc)
        now_utc = (now or datetime.now(tz=timezone.utc)).astimezone(timezone.utc)

        candidates: list[tuple[NotificationType, datetime]] = []
        if settings.confirmations_enabled:
            candidates.append(("APPOINTMENT_CONFIRMATION", now_utc))
        if settings.reminder_24h_enabled:
            rem_24h = appt_utc - timedelta(hours=24)
            if rem_24h > now_utc:
                candidates.append(("APPOINTMENT_REMINDER_24H", rem_24h))
        if settings.reminder_2h_enabled:
            rem_2h = appt_utc - timedelta(hours=2)
            if rem_2h > now_utc:
                candidates.append(("APPOINTMENT_REMINDER_2H", rem_2h))

        scheduled: list[NotificationRecord] = []
        for notif_type, scheduled_at in candidates:
            message = render_notification_message(
                notif_type,
                language=settings.template_language,
                custom_templates=settings.templates,
                patient_name=appointment.patient_name,
                clinic_name=clinic.name,
                doctor_name=doctor_name,
                appointment_date=appointment.appointment_date.isoformat(),
                appointment_time=appointment.start_time,
            )
            record = NotificationRecord(
                notification_id=f"ntf_{uuid.uuid4().hex[:12]}",
                clinic_id=clinic.clinic_id,
                patient_id=appointment.patient_id,
                appointment_id=appointment.appointment_id,
                notification_type=notif_type,
                channel=settings.channel,
                recipient=appointment.patient_phone,
                message=message,
                scheduled_at=scheduled_at,
                status="PENDING",
                retry_count=0,
                created_at=now_utc,
                updated_at=now_utc,
            )
            saved, created = self._notification_repo.create_if_not_exists(record)
            if created:
                scheduled.append(saved)

        self._logger.info(
            "Scheduled %d notification(s) (clinic=%s, appt=%s, channel=%s)",
            len(scheduled),
            clinic.clinic_id,
            appointment.appointment_id,
            settings.channel,
        )
        return scheduled

    def cancel_for_appointment(self, clinic_id: str, appointment_id: str) -> int:
        """Cancel any pending notification jobs for a clinic's appointment."""
        return self._notification_repo.cancel_pending_for_appointment(
            clinic_id, appointment_id, datetime.now(tz=timezone.utc)
        )

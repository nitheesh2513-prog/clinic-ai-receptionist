"""Unit tests for NotificationSchedulerService, NotificationWorker, and templates."""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.core.exceptions import ConfigurationError
from app.jobs.notification_worker import NotificationWorker
from app.notifications.providers import (
    DeliveryReceipt,
    MockNotificationProvider,
    NotificationDispatcher,
    UnconfiguredChannelProvider,
)
from app.scheduling.notification_scheduler import NotificationSchedulerService
from app.schemas.appointment import AppointmentRecord
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem
from app.schemas.notification import ClinicNotificationSettingsUpdate
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.notification_repository import InMemoryNotificationRepository


def _setup():
    clinic_a = ClinicConfig(
        clinic_id="clinic-a",
        name="Alpha Clinic",
        timezone="Asia/Kolkata",
        doctors=[ClinicDoctorItem(doctor_id="doc-1", name="Dr. Kumar", speciality="General")],
    )
    clinic_b = ClinicConfig(clinic_id="clinic-b", name="Beta Clinic", timezone="UTC")
    clinic_repo = InMemoryClinicRepository([clinic_a, clinic_b])
    notif_repo = InMemoryNotificationRepository()
    scheduler = NotificationSchedulerService(clinic_repo, notif_repo)
    mock_provider = MockNotificationProvider()
    dispatcher = NotificationDispatcher(
        {
            "mock": mock_provider,
            "sms": UnconfiguredChannelProvider("sms"),
            "whatsapp": UnconfiguredChannelProvider("whatsapp"),
        }
    )
    worker = NotificationWorker(
        notif_repo,
        dispatcher,
        base_backoff_seconds=30.0,
        max_backoff_seconds=120.0,
        stale_processing_seconds=60.0,
    )
    return clinic_repo, notif_repo, scheduler, mock_provider, worker


def _make_appointment(
    *,
    clinic_id: str = "clinic-a",
    appt_date: date,
    start_time: str = "14:00",
    status: str = "CONFIRMED",
    phone: str = "+919876543210",
) -> AppointmentRecord:
    now = datetime.now(tz=timezone.utc)
    return AppointmentRecord(
        appointment_id="apt_test001",
        clinic_id=clinic_id,
        doctor_id="doc-1",
        patient_id="pat_1",
        patient_name="Arun",
        patient_phone=phone,
        appointment_date=appt_date,
        start_time=start_time,
        end_time="14:30",
        appointment_status=status,  # type: ignore[arg-type]
        timezone="Asia/Kolkata",
        created_at=now,
        updated_at=now,
    )


def test_confirmation_24h_2h_scheduling_and_timezone_correctness() -> None:
    """Verify confirmation, 24h, and 2h reminders are scheduled in accurate UTC."""
    _, _, scheduler, _, _ = _setup()
    tz = ZoneInfo("Asia/Kolkata")
    now_local = datetime(2099, 5, 1, 10, 0, tzinfo=tz)
    appt_date = date(2099, 5, 3)  # 52 hours later

    appt = _make_appointment(appt_date=appt_date, start_time="14:00")
    jobs = scheduler.schedule_for_confirmed_appointment(
        appt, now=now_local.astimezone(timezone.utc)
    )

    types = {j.notification_type: j for j in jobs}
    assert set(types.keys()) == {
        "APPOINTMENT_CONFIRMATION",
        "APPOINTMENT_REMINDER_24H",
        "APPOINTMENT_REMINDER_2H",
    }

    expected_appt_utc = datetime(2099, 5, 3, 14, 0, tzinfo=tz).astimezone(timezone.utc)
    assert types["APPOINTMENT_REMINDER_24H"].scheduled_at == expected_appt_utc - timedelta(hours=24)
    assert types["APPOINTMENT_REMINDER_2H"].scheduled_at == expected_appt_utc - timedelta(hours=2)
    assert "Alpha Clinic" in types["APPOINTMENT_CONFIRMATION"].message
    assert "Dr. Kumar" in types["APPOINTMENT_CONFIRMATION"].message


def test_past_reminders_skipped_and_duplicate_jobs_prevented() -> None:
    """Verify close-to-start appointments skip past reminders and deduplicate."""
    _, notif_repo, scheduler, _, _ = _setup()
    tz = ZoneInfo("Asia/Kolkata")
    now_local = datetime(2099, 5, 1, 13, 0, tzinfo=tz)
    appt = _make_appointment(appt_date=date(2099, 5, 1), start_time="14:00")  # 1 hour away

    first = scheduler.schedule_for_confirmed_appointment(
        appt, now=now_local.astimezone(timezone.utc)
    )
    assert [j.notification_type for j in first] == ["APPOINTMENT_CONFIRMATION"]

    # Duplicate call schedules 0 additional jobs
    second = scheduler.schedule_for_confirmed_appointment(
        appt, now=now_local.astimezone(timezone.utc)
    )
    assert second == []
    assert len(notif_repo.list_for_clinic("clinic-a")) == 1


def test_patient_opt_out_and_cancelled_appointment_handling() -> None:
    """Verify opt-out skips scheduling and cancellation cancels PENDING jobs."""
    _, notif_repo, scheduler, _, _ = _setup()
    tz = ZoneInfo("Asia/Kolkata")
    now_utc = datetime(2099, 5, 1, 10, 0, tzinfo=tz).astimezone(timezone.utc)
    appt = _make_appointment(appt_date=date(2099, 5, 3), start_time="14:00")

    assert scheduler.schedule_for_confirmed_appointment(appt, patient_opt_out=True, now=now_utc) == []

    scheduler.schedule_for_confirmed_appointment(appt, now=now_utc)
    cancelled_count = scheduler.cancel_for_appointment("clinic-a", appt.appointment_id)
    assert cancelled_count == 3
    assert all(j.status == "CANCELLED" for j in notif_repo.list_for_clinic("clinic-a"))


@pytest.mark.anyio
async def test_worker_delivery_duplicate_protection_and_restart_recovery() -> None:
    """Verify worker delivery, atomic claiming, and stale PROCESSING recovery."""
    _, notif_repo, scheduler, mock_provider, worker = _setup()
    now_utc = datetime(2099, 5, 1, 10, 0, tzinfo=timezone.utc)
    appt = _make_appointment(appt_date=date(2099, 5, 1), start_time="18:00")
    jobs = scheduler.schedule_for_confirmed_appointment(appt, now=now_utc)
    conf_job = next(j for j in jobs if j.notification_type == "APPOINTMENT_CONFIRMATION")

    # Simulate two workers racing to claim due jobs
    claim_1 = notif_repo.claim_due_jobs(now_utc)
    claim_2 = notif_repo.claim_due_jobs(now_utc)
    assert len(claim_1) == 1
    assert len(claim_2) == 0

    # Simulate worker crash leaving job in PROCESSING, then restart recovery after stale timeout
    recovered = notif_repo.recover_stuck_processing(
        stale_before=now_utc + timedelta(seconds=60),
        now=now_utc + timedelta(seconds=61),
    )
    assert recovered == 1

    processed = await worker.run_once(now=now_utc + timedelta(seconds=62))
    assert processed == 1
    assert len(mock_provider.sent_records) == 1
    assert notif_repo.get_by_id("clinic-a", conf_job.notification_id).status == "SENT"


@pytest.mark.anyio
async def test_worker_exponential_backoff_and_max_retries() -> None:
    """Verify temporary failure retries with backoff and stops at max_retries."""
    clinic_repo, notif_repo, scheduler, _, _ = _setup()
    notif_repo.update_settings(
        "clinic-a", ClinicNotificationSettingsUpdate(max_retries=2)
    )

    class _FlakyProvider:
        def __init__(self) -> None:
            self.attempts = 0

        async def send(self, notification) -> DeliveryReceipt:
            self.attempts += 1
            raise RuntimeError("Temporary provider error")

        async def health_check(self) -> bool:
            return True

    flaky = _FlakyProvider()
    worker = NotificationWorker(
        notif_repo,
        NotificationDispatcher({"mock": flaky}),
        base_backoff_seconds=30.0,
        max_backoff_seconds=120.0,
    )

    t0 = datetime(2099, 5, 1, 10, 0, tzinfo=timezone.utc)
    appt = _make_appointment(appt_date=date(2099, 5, 1), start_time="11:00")
    jobs = scheduler.schedule_for_confirmed_appointment(appt, now=t0)
    job_id = jobs[0].notification_id

    # Attempt 1 fails -> retry_count=1, PENDING at t0 + 30s
    await worker.run_once(now=t0)
    j1 = notif_repo.get_by_id("clinic-a", job_id)
    assert j1.status == "PENDING"
    assert j1.retry_count == 1
    assert j1.scheduled_at == t0 + timedelta(seconds=30)

    # Attempt 2 fails -> retry_count=2, PENDING at t1 + 60s
    t1 = t0 + timedelta(seconds=30)
    await worker.run_once(now=t1)
    j2 = notif_repo.get_by_id("clinic-a", job_id)
    assert j2.status == "PENDING"
    assert j2.retry_count == 2
    assert j2.scheduled_at == t1 + timedelta(seconds=60)

    # Attempt 3 fails -> exceeds max_retries=2 -> FAILED
    t2 = t1 + timedelta(seconds=60)
    await worker.run_once(now=t2)
    j3 = notif_repo.get_by_id("clinic-a", job_id)
    assert j3.status == "FAILED"
    assert j3.retry_count == 3


@pytest.mark.anyio
async def test_clinic_settings_isolation_and_unconfigured_channel() -> None:
    """Verify clinic settings isolation and unconfigured SMS/WhatsApp safety."""
    _, notif_repo, _, _, _ = _setup()
    notif_repo.update_settings(
        "clinic-a",
        ClinicNotificationSettingsUpdate(reminder_24h_enabled=False, channel="sms"),
    )
    sa = notif_repo.get_settings("clinic-a")
    sb = notif_repo.get_settings("clinic-b")
    assert sa.reminder_24h_enabled is False
    assert sa.channel == "sms"
    assert sb.reminder_24h_enabled is True
    assert sb.channel == "mock"

    sms_stub = UnconfiguredChannelProvider("sms")
    assert await sms_stub.health_check() is False
    with pytest.raises(ConfigurationError):
        await sms_stub.send(None)  # type: ignore[arg-type]

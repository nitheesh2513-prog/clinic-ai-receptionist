"""Notification & clinic settings repositories (In-Memory & Supabase PostgreSQL)."""

import json
import threading
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

import psycopg
from psycopg.rows import dict_row

from app.conversation.memory import validate_identifier
from app.core.exceptions import NotificationNotFoundError, NotificationRetryError
from app.schemas.notification import (
    ClinicNotificationSettings,
    ClinicNotificationSettingsUpdate,
    NotificationRecord,
    NotificationStatus,
)


@runtime_checkable
class NotificationRepository(Protocol):
    """Abstract repository for persistent notification jobs and clinic settings."""

    def create_if_not_exists(
        self, record: NotificationRecord
    ) -> tuple[NotificationRecord, bool]:
        """Idempotently insert a notification job. Returns (record, created)."""
        ...

    def list_for_clinic(
        self,
        clinic_id: str,
        *,
        status: NotificationStatus | None = None,
        appointment_id: str | None = None,
    ) -> list[NotificationRecord]:
        """List notifications scoped strictly to clinic_id."""
        ...

    def get_by_id(self, clinic_id: str, notification_id: str) -> NotificationRecord:
        """Retrieve a notification scoped strictly to clinic_id."""
        ...

    def claim_due_jobs(self, now: datetime, limit: int = 20) -> list[NotificationRecord]:
        """Atomically claim due PENDING jobs by setting status='PROCESSING'."""
        ...

    def mark_sent(self, notification_id: str, sent_at: datetime) -> NotificationRecord:
        """Mark a PROCESSING job as SENT."""
        ...

    def mark_failed_or_retry(
        self,
        notification_id: str,
        *,
        error: str,
        next_retry_at: datetime | None,
        max_retries: int,
        now: datetime,
    ) -> NotificationRecord:
        """Increment retry_count and either reschedule PENDING or mark FAILED."""
        ...

    def cancel_pending_for_appointment(
        self, clinic_id: str, appointment_id: str, now: datetime
    ) -> int:
        """Cancel all PENDING jobs for an appointment."""
        ...

    def requeue_for_retry(
        self, clinic_id: str, notification_id: str, now: datetime
    ) -> NotificationRecord:
        """Manually requeue a FAILED notification for retry."""
        ...

    def recover_stuck_processing(self, stale_before: datetime, now: datetime) -> int:
        """Reset stale PROCESSING jobs back to PENDING after worker restart."""
        ...

    def get_settings(
        self, clinic_id: str, default_timezone: str = "Asia/Kolkata"
    ) -> ClinicNotificationSettings:
        """Get clinic notification settings (returning defaults if not yet customized)."""
        ...

    def update_settings(
        self,
        clinic_id: str,
        patch: ClinicNotificationSettingsUpdate,
        default_timezone: str = "Asia/Kolkata",
    ) -> ClinicNotificationSettings:
        """Update and persist clinic-specific notification settings."""
        ...


class InMemoryNotificationRepository:
    """Thread-safe in-memory notification repository for tests & local fallback."""

    def __init__(self) -> None:
        self._jobs: dict[str, NotificationRecord] = {}
        self._dedup: dict[tuple[str, str, str], str] = {}
        self._settings: dict[str, ClinicNotificationSettings] = {}
        self._lock = threading.Lock()

    def create_if_not_exists(
        self, record: NotificationRecord
    ) -> tuple[NotificationRecord, bool]:
        dedup_key = (record.appointment_id, record.notification_type, record.channel)
        with self._lock:
            existing_id = self._dedup.get(dedup_key)
            if existing_id is not None:
                return self._jobs[existing_id].model_copy(deep=True), False
            stored = record.model_copy(deep=True)
            self._jobs[stored.notification_id] = stored
            self._dedup[dedup_key] = stored.notification_id
            return stored.model_copy(deep=True), True

    def list_for_clinic(
        self,
        clinic_id: str,
        *,
        status: NotificationStatus | None = None,
        appointment_id: str | None = None,
    ) -> list[NotificationRecord]:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            items = [
                job.model_copy(deep=True)
                for job in self._jobs.values()
                if job.clinic_id == valid_clinic
                and (status is None or job.status == status)
                and (appointment_id is None or job.appointment_id == appointment_id)
            ]
            items.sort(key=lambda j: j.created_at, reverse=True)
            return items

    def get_by_id(self, clinic_id: str, notification_id: str) -> NotificationRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            job = self._jobs.get(notification_id)
            if job is None or job.clinic_id != valid_clinic:
                raise NotificationNotFoundError(notification_id)
            return job.model_copy(deep=True)

    def claim_due_jobs(self, now: datetime, limit: int = 20) -> list[NotificationRecord]:
        claimed: list[NotificationRecord] = []
        with self._lock:
            due = [
                job
                for job in self._jobs.values()
                if job.status == "PENDING" and job.scheduled_at <= now
            ]
            due.sort(key=lambda j: j.scheduled_at)
            for job in due[:limit]:
                updated = job.model_copy(update={"status": "PROCESSING", "updated_at": now})
                self._jobs[job.notification_id] = updated
                claimed.append(updated.model_copy(deep=True))
        return claimed

    def mark_sent(self, notification_id: str, sent_at: datetime) -> NotificationRecord:
        with self._lock:
            job = self._jobs[notification_id]
            updated = job.model_copy(
                update={
                    "status": "SENT",
                    "sent_at": sent_at,
                    "last_error": None,
                    "updated_at": sent_at,
                }
            )
            self._jobs[notification_id] = updated
            return updated.model_copy(deep=True)

    def mark_failed_or_retry(
        self,
        notification_id: str,
        *,
        error: str,
        next_retry_at: datetime | None,
        max_retries: int,
        now: datetime,
    ) -> NotificationRecord:
        with self._lock:
            job = self._jobs[notification_id]
            new_retry = job.retry_count + 1
            if new_retry <= max_retries and next_retry_at is not None:
                updated = job.model_copy(
                    update={
                        "status": "PENDING",
                        "retry_count": new_retry,
                        "scheduled_at": next_retry_at,
                        "last_error": error[:500],
                        "updated_at": now,
                    }
                )
            else:
                updated = job.model_copy(
                    update={
                        "status": "FAILED",
                        "retry_count": new_retry,
                        "last_error": error[:500],
                        "updated_at": now,
                    }
                )
            self._jobs[notification_id] = updated
            return updated.model_copy(deep=True)

    def cancel_pending_for_appointment(
        self, clinic_id: str, appointment_id: str, now: datetime
    ) -> int:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        count = 0
        with self._lock:
            for nid, job in list(self._jobs.items()):
                if (
                    job.clinic_id == valid_clinic
                    and job.appointment_id == appointment_id
                    and job.status == "PENDING"
                ):
                    self._jobs[nid] = job.model_copy(
                        update={"status": "CANCELLED", "updated_at": now}
                    )
                    count += 1
        return count

    def requeue_for_retry(
        self, clinic_id: str, notification_id: str, now: datetime
    ) -> NotificationRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            job = self._jobs.get(notification_id)
            if job is None or job.clinic_id != valid_clinic:
                raise NotificationNotFoundError(notification_id)
            if job.status in ("SENT", "PROCESSING"):
                raise NotificationRetryError(
                    f"Cannot retry notification in '{job.status}' state."
                )
            updated = job.model_copy(
                update={
                    "status": "PENDING",
                    "scheduled_at": now,
                    "updated_at": now,
                }
            )
            self._jobs[notification_id] = updated
            return updated.model_copy(deep=True)

    def recover_stuck_processing(self, stale_before: datetime, now: datetime) -> int:
        recovered = 0
        with self._lock:
            for nid, job in list(self._jobs.items()):
                if job.status == "PROCESSING" and job.updated_at <= stale_before:
                    self._jobs[nid] = job.model_copy(
                        update={"status": "PENDING", "updated_at": now}
                    )
                    recovered += 1
        return recovered

    def get_settings(
        self, clinic_id: str, default_timezone: str = "Asia/Kolkata"
    ) -> ClinicNotificationSettings:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            existing = self._settings.get(valid_clinic)
            if existing is not None:
                return existing.model_copy(deep=True)
            now = datetime.now(tz=timezone.utc)
            default = ClinicNotificationSettings(
                clinic_id=valid_clinic,
                timezone=default_timezone,
                created_at=now,
                updated_at=now,
            )
            self._settings[valid_clinic] = default
            return default.model_copy(deep=True)

    def update_settings(
        self,
        clinic_id: str,
        patch: ClinicNotificationSettingsUpdate,
        default_timezone: str = "Asia/Kolkata",
    ) -> ClinicNotificationSettings:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        current = self.get_settings(valid_clinic, default_timezone=default_timezone)
        updates = patch.model_dump(exclude_none=True)
        updates["updated_at"] = datetime.now(tz=timezone.utc)
        updated = current.model_copy(update=updates)
        with self._lock:
            self._settings[valid_clinic] = updated
            return updated.model_copy(deep=True)


class PostgresNotificationRepository:
    """Durable Supabase/PostgreSQL notification repository using FOR UPDATE SKIP LOCKED."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self._dsn, row_factory=dict_row, connect_timeout=10)

    @staticmethod
    def _row_to_record(row: dict[str, Any]) -> NotificationRecord:
        return NotificationRecord(**row)

    def create_if_not_exists(
        self, record: NotificationRecord
    ) -> tuple[NotificationRecord, bool]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO notifications (
                        notification_id, clinic_id, patient_id, appointment_id,
                        notification_type, channel, recipient, message,
                        scheduled_at, sent_at, status, retry_count, last_error,
                        created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (appointment_id, notification_type, channel) DO NOTHING
                    RETURNING *
                    """,
                    (
                        record.notification_id,
                        record.clinic_id,
                        record.patient_id,
                        record.appointment_id,
                        record.notification_type,
                        record.channel,
                        record.recipient,
                        record.message,
                        record.scheduled_at,
                        record.sent_at,
                        record.status,
                        record.retry_count,
                        record.last_error,
                        record.created_at,
                        record.updated_at,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is not None:
                    conn.commit()
                    return self._row_to_record(inserted), True

                cur.execute(
                    """
                    SELECT * FROM notifications
                    WHERE appointment_id = %s AND notification_type = %s AND channel = %s
                    """,
                    (record.appointment_id, record.notification_type, record.channel),
                )
                existing = cur.fetchone()
            conn.commit()
            assert existing is not None
            return self._row_to_record(existing), False

    def list_for_clinic(
        self,
        clinic_id: str,
        *,
        status: NotificationStatus | None = None,
        appointment_id: str | None = None,
    ) -> list[NotificationRecord]:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        clauses = ["clinic_id = %s"]
        params: list[Any] = [valid_clinic]
        if status is not None:
            clauses.append("status = %s")
            params.append(status)
        if appointment_id is not None:
            clauses.append("appointment_id = %s")
            params.append(appointment_id)

        query = f"SELECT * FROM notifications WHERE {' AND '.join(clauses)} ORDER BY created_at DESC"
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(query, params)
            return [self._row_to_record(r) for r in cur.fetchall()]

    def get_by_id(self, clinic_id: str, notification_id: str) -> NotificationRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM notifications WHERE clinic_id = %s AND notification_id = %s",
                (valid_clinic, notification_id),
            )
            row = cur.fetchone()
        if row is None:
            raise NotificationNotFoundError(notification_id)
        return self._row_to_record(row)

    def claim_due_jobs(self, now: datetime, limit: int = 20) -> list[NotificationRecord]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    WITH due AS (
                        SELECT notification_id
                        FROM notifications
                        WHERE status = 'PENDING' AND scheduled_at <= %s
                        ORDER BY scheduled_at ASC
                        FOR UPDATE SKIP LOCKED
                        LIMIT %s
                    )
                    UPDATE notifications n
                    SET status = 'PROCESSING', updated_at = %s
                    FROM due
                    WHERE n.notification_id = due.notification_id
                    RETURNING n.*
                    """,
                    (now, limit, now),
                )
                rows = cur.fetchall()
            conn.commit()
        return [self._row_to_record(r) for r in rows]

    def mark_sent(self, notification_id: str, sent_at: datetime) -> NotificationRecord:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE notifications
                    SET status = 'SENT', sent_at = %s, last_error = NULL, updated_at = %s
                    WHERE notification_id = %s
                    RETURNING *
                    """,
                    (sent_at, sent_at, notification_id),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise NotificationNotFoundError(notification_id)
        return self._row_to_record(row)

    def mark_failed_or_retry(
        self,
        notification_id: str,
        *,
        error: str,
        next_retry_at: datetime | None,
        max_retries: int,
        now: datetime,
    ) -> NotificationRecord:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE notifications
                    SET
                        retry_count = retry_count + 1,
                        status = CASE
                            WHEN retry_count + 1 <= %s AND %s IS NOT NULL THEN 'PENDING'
                            ELSE 'FAILED'
                        END,
                        scheduled_at = CASE
                            WHEN retry_count + 1 <= %s AND %s IS NOT NULL THEN %s
                            ELSE scheduled_at
                        END,
                        last_error = %s,
                        updated_at = %s
                    WHERE notification_id = %s
                    RETURNING *
                    """,
                    (
                        max_retries,
                        next_retry_at,
                        max_retries,
                        next_retry_at,
                        next_retry_at,
                        error[:500],
                        now,
                        notification_id,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise NotificationNotFoundError(notification_id)
        return self._row_to_record(row)

    def cancel_pending_for_appointment(
        self, clinic_id: str, appointment_id: str, now: datetime
    ) -> int:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE notifications
                    SET status = 'CANCELLED', updated_at = %s
                    WHERE clinic_id = %s AND appointment_id = %s AND status = 'PENDING'
                    """,
                    (now, valid_clinic, appointment_id),
                )
                count = cur.rowcount
            conn.commit()
        return count

    def requeue_for_retry(
        self, clinic_id: str, notification_id: str, now: datetime
    ) -> NotificationRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status FROM notifications WHERE clinic_id = %s AND notification_id = %s",
                    (valid_clinic, notification_id),
                )
                row = cur.fetchone()
                if row is None:
                    raise NotificationNotFoundError(notification_id)
                if row["status"] in ("SENT", "PROCESSING"):
                    raise NotificationRetryError(
                        f"Cannot retry notification in '{row['status']}' state."
                    )
                cur.execute(
                    """
                    UPDATE notifications
                    SET status = 'PENDING', scheduled_at = %s, updated_at = %s
                    WHERE clinic_id = %s AND notification_id = %s
                    RETURNING *
                    """,
                    (now, now, valid_clinic, notification_id),
                )
                updated = cur.fetchone()
            conn.commit()
        assert updated is not None
        return self._row_to_record(updated)

    def recover_stuck_processing(self, stale_before: datetime, now: datetime) -> int:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE notifications
                    SET status = 'PENDING', updated_at = %s
                    WHERE status = 'PROCESSING' AND updated_at <= %s
                    """,
                    (now, stale_before),
                )
                count = cur.rowcount
            conn.commit()
        return count

    def get_settings(
        self, clinic_id: str, default_timezone: str = "Asia/Kolkata"
    ) -> ClinicNotificationSettings:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM clinic_notification_settings WHERE clinic_id = %s",
                    (valid_clinic,),
                )
                row = cur.fetchone()
                if row is not None:
                    return ClinicNotificationSettings(**row)

                now = datetime.now(tz=timezone.utc)
                cur.execute(
                    """
                    INSERT INTO clinic_notification_settings (
                        clinic_id, timezone, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (clinic_id) DO NOTHING
                    RETURNING *
                    """,
                    (valid_clinic, default_timezone, now, now),
                )
                inserted = cur.fetchone()
                if inserted is None:
                    cur.execute(
                        "SELECT * FROM clinic_notification_settings WHERE clinic_id = %s",
                        (valid_clinic,),
                    )
                    inserted = cur.fetchone()
            conn.commit()
        assert inserted is not None
        return ClinicNotificationSettings(**inserted)

    def update_settings(
        self,
        clinic_id: str,
        patch: ClinicNotificationSettingsUpdate,
        default_timezone: str = "Asia/Kolkata",
    ) -> ClinicNotificationSettings:
        current = self.get_settings(clinic_id, default_timezone=default_timezone)
        updates = patch.model_dump(exclude_none=True)
        merged = current.model_copy(
            update={**updates, "updated_at": datetime.now(tz=timezone.utc)}
        )
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE clinic_notification_settings
                    SET confirmations_enabled = %s,
                        reminder_24h_enabled = %s,
                        reminder_2h_enabled = %s,
                        timezone = %s,
                        channel = %s,
                        max_retries = %s,
                        template_language = %s,
                        templates = %s::jsonb,
                        updated_at = %s
                    WHERE clinic_id = %s
                    RETURNING *
                    """,
                    (
                        merged.confirmations_enabled,
                        merged.reminder_24h_enabled,
                        merged.reminder_2h_enabled,
                        merged.timezone,
                        merged.channel,
                        merged.max_retries,
                        merged.template_language,
                        json.dumps(merged.templates),
                        merged.updated_at,
                        merged.clinic_id,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return ClinicNotificationSettings(**row)

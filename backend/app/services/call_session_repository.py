"""Persistent & in-memory call session and clinic telephony settings repositories."""

import threading
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

import psycopg
from psycopg.rows import dict_row

from app.conversation.memory import validate_identifier
from app.core.exceptions import CallSessionNotFoundError, InputValidationError
from app.schemas.telephony import (
    CallSessionRecord,
    CallStatus,
    ClinicTelephonySettings,
    ClinicTelephonySettingsUpdate,
    TransferStatus,
)


@runtime_checkable
class CallSessionRepository(Protocol):
    """Abstract repository for clinic telephony settings and call sessions."""

    def get_settings(self, clinic_id: str) -> ClinicTelephonySettings | None:
        ...

    def upsert_settings(
        self, clinic_id: str, data: ClinicTelephonySettingsUpdate
    ) -> ClinicTelephonySettings:
        ...

    def find_clinic_by_phone(self, exotel_phone_number: str) -> ClinicTelephonySettings | None:
        ...

    def create_call_if_not_exists(
        self, record: CallSessionRecord
    ) -> tuple[CallSessionRecord, bool]:
        ...

    def get_by_id(self, clinic_id: str, call_id: str) -> CallSessionRecord:
        ...

    def get_by_exotel_sid(self, exotel_call_sid: str) -> CallSessionRecord | None:
        ...

    def list_for_clinic(self, clinic_id: str) -> list[CallSessionRecord]:
        ...

    def has_active_outbound_call(self, clinic_id: str, to_number: str) -> bool:
        ...

    def update_status(
        self,
        exotel_call_sid: str,
        *,
        status: CallStatus,
        duration_seconds: int | None = None,
        ended_at: datetime | None = None,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord | None:
        ...

    def update_transfer_status(
        self,
        clinic_id: str,
        call_id: str,
        *,
        transfer_status: TransferStatus,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord:
        ...


class InMemoryCallSessionRepository:
    """Thread-safe in-memory call session & telephony settings store."""

    def __init__(self) -> None:
        self._settings: dict[str, ClinicTelephonySettings] = {}
        self._phone_to_clinic: dict[str, str] = {}
        self._calls: dict[tuple[str, str], CallSessionRecord] = {}
        self._sid_index: dict[str, tuple[str, str]] = {}
        self._lock = threading.Lock()

    def get_settings(self, clinic_id: str) -> ClinicTelephonySettings | None:
        valid_id = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            cfg = self._settings.get(valid_id)
            return cfg.model_copy(deep=True) if cfg else None

    def upsert_settings(
        self, clinic_id: str, data: ClinicTelephonySettingsUpdate
    ) -> ClinicTelephonySettings:
        valid_id = validate_identifier(clinic_id, "clinic_id")
        now = datetime.now(tz=timezone.utc)
        with self._lock:
            existing_owner = self._phone_to_clinic.get(data.exotel_phone_number)
            if existing_owner and existing_owner != valid_id:
                raise InputValidationError(
                    "This Exotel phone number is already assigned to another clinic."
                )
            prev = self._settings.get(valid_id)
            if prev and prev.exotel_phone_number != data.exotel_phone_number:
                self._phone_to_clinic.pop(prev.exotel_phone_number, None)

            cfg = ClinicTelephonySettings(
                clinic_id=valid_id,
                exotel_account_ref=data.exotel_account_ref,
                exotel_phone_number=data.exotel_phone_number,
                enabled=data.enabled,
                inbound_enabled=data.inbound_enabled,
                outbound_enabled=data.outbound_enabled,
                staff_transfer_number=data.staff_transfer_number,
                timezone=data.timezone,
                business_hours=data.business_hours,
                after_hours_message=data.after_hours_message,
                recording_enabled=data.recording_enabled,
                created_at=prev.created_at if prev else now,
                updated_at=now,
            )
            self._settings[valid_id] = cfg
            self._phone_to_clinic[data.exotel_phone_number] = valid_id
            return cfg.model_copy(deep=True)

    def find_clinic_by_phone(self, exotel_phone_number: str) -> ClinicTelephonySettings | None:
        with self._lock:
            cid = self._phone_to_clinic.get(exotel_phone_number.strip())
            if cid is None:
                return None
            cfg = self._settings.get(cid)
            return cfg.model_copy(deep=True) if cfg else None

    def create_call_if_not_exists(
        self, record: CallSessionRecord
    ) -> tuple[CallSessionRecord, bool]:
        with self._lock:
            existing_key = self._sid_index.get(record.exotel_call_sid)
            if existing_key is not None:
                return self._calls[existing_key].model_copy(deep=True), False
            stored = record.model_copy(deep=True)
            key = (stored.clinic_id, stored.call_id)
            self._calls[key] = stored
            self._sid_index[stored.exotel_call_sid] = key
            return stored.model_copy(deep=True), True

    def get_by_id(self, clinic_id: str, call_id: str) -> CallSessionRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            rec = self._calls.get((valid_clinic, call_id))
            if rec is None:
                raise CallSessionNotFoundError(call_id)
            return rec.model_copy(deep=True)

    def get_by_exotel_sid(self, exotel_call_sid: str) -> CallSessionRecord | None:
        with self._lock:
            key = self._sid_index.get(exotel_call_sid)
            if key is None:
                return None
            return self._calls[key].model_copy(deep=True)

    def list_for_clinic(self, clinic_id: str) -> list[CallSessionRecord]:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            items = [
                rec.model_copy(deep=True)
                for (cid, _), rec in self._calls.items()
                if cid == valid_clinic
            ]
            items.sort(key=lambda r: r.started_at, reverse=True)
            return items

    def has_active_outbound_call(self, clinic_id: str, to_number: str) -> bool:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            return any(
                rec.clinic_id == valid_clinic
                and rec.call_direction == "OUTBOUND"
                and rec.destination_number == to_number
                and rec.call_status in ("INITIATED", "RINGING", "IN_PROGRESS")
                for rec in self._calls.values()
            )

    def update_status(
        self,
        exotel_call_sid: str,
        *,
        status: CallStatus,
        duration_seconds: int | None = None,
        ended_at: datetime | None = None,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord | None:
        with self._lock:
            key = self._sid_index.get(exotel_call_sid)
            if key is None:
                return None
            rec = self._calls[key]
            updated = rec.model_copy(
                update={
                    "call_status": status,
                    "duration_seconds": (
                        duration_seconds if duration_seconds is not None else rec.duration_seconds
                    ),
                    "ended_at": ended_at if ended_at is not None else rec.ended_at,
                    "answered_at": (
                        now
                        if status == "IN_PROGRESS" and rec.answered_at is None
                        else rec.answered_at
                    ),
                    "last_error": error[:400] if error else rec.last_error,
                    "updated_at": now,
                }
            )
            self._calls[key] = updated
            return updated.model_copy(deep=True)

    def update_transfer_status(
        self,
        clinic_id: str,
        call_id: str,
        *,
        transfer_status: TransferStatus,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._lock:
            key = (valid_clinic, call_id)
            rec = self._calls.get(key)
            if rec is None:
                raise CallSessionNotFoundError(call_id)
            updated = rec.model_copy(
                update={
                    "transfer_status": transfer_status,
                    "last_error": error[:400] if error else rec.last_error,
                    "updated_at": now,
                }
            )
            self._calls[key] = updated
            return updated.model_copy(deep=True)


class PostgresCallSessionRepository:
    """Supabase/PostgreSQL repository for clinic telephony settings and call sessions."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(self._dsn, row_factory=dict_row, connect_timeout=10)

    def get_settings(self, clinic_id: str) -> ClinicTelephonySettings | None:
        valid_id = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM clinic_telephony_settings WHERE clinic_id = %s",
                (valid_id,),
            )
            row = cur.fetchone()
        return ClinicTelephonySettings(**row) if row else None

    def upsert_settings(
        self, clinic_id: str, data: ClinicTelephonySettingsUpdate
    ) -> ClinicTelephonySettings:
        valid_id = validate_identifier(clinic_id, "clinic_id")
        now = datetime.now(tz=timezone.utc)
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT clinic_id FROM clinic_telephony_settings WHERE exotel_phone_number = %s",
                    (data.exotel_phone_number,),
                )
                owner = cur.fetchone()
                if owner and owner["clinic_id"] != valid_id:
                    raise InputValidationError(
                        "This Exotel phone number is already assigned to another clinic."
                    )

                cur.execute(
                    """
                    INSERT INTO clinic_telephony_settings (
                        clinic_id, exotel_account_ref, exotel_phone_number,
                        enabled, inbound_enabled, outbound_enabled,
                        staff_transfer_number, timezone, business_hours,
                        after_hours_message, recording_enabled, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (clinic_id) DO UPDATE SET
                        exotel_account_ref = EXCLUDED.exotel_account_ref,
                        exotel_phone_number = EXCLUDED.exotel_phone_number,
                        enabled = EXCLUDED.enabled,
                        inbound_enabled = EXCLUDED.inbound_enabled,
                        outbound_enabled = EXCLUDED.outbound_enabled,
                        staff_transfer_number = EXCLUDED.staff_transfer_number,
                        timezone = EXCLUDED.timezone,
                        business_hours = EXCLUDED.business_hours,
                        after_hours_message = EXCLUDED.after_hours_message,
                        recording_enabled = EXCLUDED.recording_enabled,
                        updated_at = EXCLUDED.updated_at
                    RETURNING *
                    """,
                    (
                        valid_id,
                        data.exotel_account_ref,
                        data.exotel_phone_number,
                        data.enabled,
                        data.inbound_enabled,
                        data.outbound_enabled,
                        data.staff_transfer_number,
                        data.timezone,
                        data.business_hours,
                        data.after_hours_message,
                        data.recording_enabled,
                        now,
                        now,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        assert row is not None
        return ClinicTelephonySettings(**row)

    def find_clinic_by_phone(self, exotel_phone_number: str) -> ClinicTelephonySettings | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM clinic_telephony_settings WHERE exotel_phone_number = %s",
                (exotel_phone_number.strip(),),
            )
            row = cur.fetchone()
        return ClinicTelephonySettings(**row) if row else None

    def create_call_if_not_exists(
        self, record: CallSessionRecord
    ) -> tuple[CallSessionRecord, bool]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO call_sessions (
                        call_id, clinic_id, exotel_call_sid, caller_number,
                        destination_number, call_direction, call_status, session_id,
                        started_at, answered_at, ended_at, duration_seconds,
                        transfer_status, last_error, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (exotel_call_sid) DO NOTHING
                    RETURNING *
                    """,
                    (
                        record.call_id,
                        record.clinic_id,
                        record.exotel_call_sid,
                        record.caller_number,
                        record.destination_number,
                        record.call_direction,
                        record.call_status,
                        record.session_id,
                        record.started_at,
                        record.answered_at,
                        record.ended_at,
                        record.duration_seconds,
                        record.transfer_status,
                        record.last_error,
                        record.created_at,
                        record.updated_at,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is not None:
                    conn.commit()
                    return CallSessionRecord(**inserted), True

                cur.execute(
                    "SELECT * FROM call_sessions WHERE exotel_call_sid = %s",
                    (record.exotel_call_sid,),
                )
                existing = cur.fetchone()
            conn.commit()
        assert existing is not None
        return CallSessionRecord(**existing), False

    def get_by_id(self, clinic_id: str, call_id: str) -> CallSessionRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM call_sessions WHERE clinic_id = %s AND call_id = %s",
                (valid_clinic, call_id),
            )
            row = cur.fetchone()
        if row is None:
            raise CallSessionNotFoundError(call_id)
        return CallSessionRecord(**row)

    def get_by_exotel_sid(self, exotel_call_sid: str) -> CallSessionRecord | None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM call_sessions WHERE exotel_call_sid = %s",
                (exotel_call_sid,),
            )
            row = cur.fetchone()
        return CallSessionRecord(**row) if row else None

    def list_for_clinic(self, clinic_id: str) -> list[CallSessionRecord]:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM call_sessions WHERE clinic_id = %s ORDER BY started_at DESC",
                (valid_clinic,),
            )
            return [CallSessionRecord(**r) for r in cur.fetchall()]

    def has_active_outbound_call(self, clinic_id: str, to_number: str) -> bool:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM call_sessions
                WHERE clinic_id = %s
                  AND call_direction = 'OUTBOUND'
                  AND destination_number = %s
                  AND call_status IN ('INITIATED', 'RINGING', 'IN_PROGRESS')
                LIMIT 1
                """,
                (valid_clinic, to_number),
            )
            return cur.fetchone() is not None

    def update_status(
        self,
        exotel_call_sid: str,
        *,
        status: CallStatus,
        duration_seconds: int | None = None,
        ended_at: datetime | None = None,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord | None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE call_sessions
                    SET call_status = %s,
                        duration_seconds = COALESCE(%s, duration_seconds),
                        ended_at = COALESCE(%s, ended_at),
                        answered_at = CASE
                            WHEN %s = 'IN_PROGRESS' AND answered_at IS NULL THEN %s
                            ELSE answered_at
                        END,
                        last_error = COALESCE(%s, last_error),
                        updated_at = %s
                    WHERE exotel_call_sid = %s
                    RETURNING *
                    """,
                    (
                        status,
                        duration_seconds,
                        ended_at,
                        status,
                        now,
                        error[:400] if error else None,
                        now,
                        exotel_call_sid,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        return CallSessionRecord(**row) if row else None

    def update_transfer_status(
        self,
        clinic_id: str,
        call_id: str,
        *,
        transfer_status: TransferStatus,
        error: str | None = None,
        now: datetime,
    ) -> CallSessionRecord:
        valid_clinic = validate_identifier(clinic_id, "clinic_id")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE call_sessions
                    SET transfer_status = %s,
                        last_error = COALESCE(%s, last_error),
                        updated_at = %s
                    WHERE clinic_id = %s AND call_id = %s
                    RETURNING *
                    """,
                    (
                        transfer_status,
                        error[:400] if error else None,
                        now,
                        valid_clinic,
                        call_id,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
        if row is None:
            raise CallSessionNotFoundError(call_id)
        return CallSessionRecord(**row)

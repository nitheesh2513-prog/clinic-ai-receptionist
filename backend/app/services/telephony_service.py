"""Exotel inbound/outbound call orchestration and human handoff service."""

import uuid
from datetime import datetime, timezone

from app.core.rate_limit import SlidingWindowRateLimiter
from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ClinicNotFoundError,
    ConfigurationError,
    InputValidationError,
    SlotUnavailableError,
)
from app.core.logging import get_logger
from app.integrations.telephony.exotel_client import TelephonyProvider
from app.schemas.telephony import (
    CallHistoryItem,
    CallSessionRecord,
    CallStatus,
    InboundWebhookResponse,
    OutboundCallRequest,
    TransferCallRequest,
)
from app.services.call_session_repository import CallSessionRepository
from app.services.clinic_repository import ClinicRepository
from app.utils.phone import mask_phone_number

_EXOTEL_STATUS_MAP: dict[str, CallStatus] = {
    "initiated": "INITIATED",
    "ringing": "RINGING",
    "in-progress": "IN_PROGRESS",
    "completed": "COMPLETED",
    "failed": "FAILED",
    "busy": "BUSY",
    "no-answer": "NO_ANSWER",
    "canceled": "CANCELLED",
    "cancelled": "CANCELLED",
}

_TERMINAL_STATUSES = {"COMPLETED", "FAILED", "BUSY", "NO_ANSWER", "CANCELLED"}


class TelephonyService:
    """Coordinates Exotel inbound webhooks, outbound calls, status updates, and transfers."""

    def __init__(
        self,
        clinic_repo: ClinicRepository,
        call_repo: CallSessionRepository,
        telephony_provider: TelephonyProvider,
        settings: Settings,
        outbound_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self._clinic_repo = clinic_repo
        self._call_repo = call_repo
        self._provider = telephony_provider
        self._settings = settings
        self._outbound_limiter = outbound_limiter or SlidingWindowRateLimiter(
            max_requests=settings.TELEPHONY_OUTBOUND_RATE_LIMIT_PER_MINUTE,
            window_seconds=60,
        )
        self._logger = get_logger("app.services.telephony")

    def _build_stream_url(self, clinic_id: str, session_id: str) -> str | None:
        base = (self._settings.EXOTEL_WEBHOOK_BASE_URL or "").strip()
        if not base:
            return None
        ws_base = base.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
        return f"{ws_base}/api/v1/telephony/exotel/stream?clinic_id={clinic_id}&session_id={session_id}"

    def handle_inbound_webhook(
        self,
        *,
        exotel_call_sid: str,
        from_number: str,
        to_number: str,
    ) -> InboundWebhookResponse:
        """Identify clinic by Exotel number, deduplicate CallSid, and create call session."""
        if not exotel_call_sid.strip():
            raise InputValidationError("CallSid is required.")

        tel_settings = self._call_repo.find_clinic_by_phone(to_number)
        if tel_settings is None:
            raise ClinicNotFoundError(f"phone:{to_number}")

        if not tel_settings.enabled or not tel_settings.inbound_enabled:
            raise InputValidationError("Inbound telephony is disabled for this clinic.")

        clinic = self._clinic_repo.get_clinic(tel_settings.clinic_id)
        now = datetime.now(tz=timezone.utc)
        call_id = f"call_{uuid.uuid4().hex[:12]}"
        session_id = f"tel_{uuid.uuid4().hex[:12]}"

        record = CallSessionRecord(
            call_id=call_id,
            clinic_id=clinic.clinic_id,
            exotel_call_sid=exotel_call_sid.strip(),
            caller_number=from_number.strip(),
            destination_number=to_number.strip(),
            call_direction="INBOUND",
            call_status="RINGING",
            session_id=session_id,
            started_at=now,
            created_at=now,
            updated_at=now,
        )
        saved, created = self._call_repo.create_call_if_not_exists(record)

        if clinic.personality.greeting_style:
            greeting = clinic.personality.greeting_style
        else:
            rec_name = clinic.personality.receptionist_name
            intro = f"I'm {rec_name}, your AI receptionist" if rec_name else "I'm your AI receptionist"
            greeting = f"Vanakkam! Welcome to {clinic.name}. {intro}. How can I help you today?"

        self._logger.info(
            "Inbound call processed (clinic=%s, call_id=%s, dedup=%s)",
            clinic.clinic_id,
            saved.call_id,
            not created,
        )
        return InboundWebhookResponse(
            call_id=saved.call_id,
            clinic_id=saved.clinic_id,
            session_id=saved.session_id,
            greeting_text=greeting,
            stream_ws_url=self._build_stream_url(saved.clinic_id, saved.session_id),
            deduplicated=not created,
        )

    def handle_status_callback(
        self,
        *,
        exotel_call_sid: str,
        raw_status: str,
        duration_seconds: int | None = None,
        error: str | None = None,
    ) -> CallSessionRecord | None:
        """Idempotently update call session status from Exotel StatusCallback."""
        normalized = _EXOTEL_STATUS_MAP.get(raw_status.strip().lower(), "FAILED")
        now = datetime.now(tz=timezone.utc)
        ended_at = now if normalized in _TERMINAL_STATUSES else None
        return self._call_repo.update_status(
            exotel_call_sid.strip(),
            status=normalized,
            duration_seconds=duration_seconds,
            ended_at=ended_at,
            error=error,
            now=now,
        )

    async def initiate_outbound_call(self, request: OutboundCallRequest) -> CallSessionRecord:
        """Initiate a consented, rate-limited outbound call via Exotel."""
        clinic = self._clinic_repo.get_clinic(request.clinic_id)
        tel_settings = self._call_repo.get_settings(clinic.clinic_id)
        if tel_settings is None or not tel_settings.enabled or not tel_settings.outbound_enabled:
            raise ConfigurationError("Outbound telephony is not enabled for this clinic.")

        if not request.consent_verified or not request.dnd_checked:
            raise InputValidationError(
                "Outbound calls require explicit patient consent_verified=True and dnd_checked=True."
            )

        self._outbound_limiter.check(clinic.clinic_id)

        if self._call_repo.has_active_outbound_call(clinic.clinic_id, request.to_number):
            raise SlotUnavailableError(
                "An active outbound call to this number is already in progress."
            )

        callback_url = (
            f"{self._settings.EXOTEL_WEBHOOK_BASE_URL.rstrip('/')}/api/v1/telephony/exotel/status"
            if self._settings.EXOTEL_WEBHOOK_BASE_URL
            else None
        )
        exotel_res = await self._provider.connect_call(
            from_number=tel_settings.exotel_phone_number,
            to_number=request.to_number,
            caller_id=tel_settings.exotel_phone_number,
            status_callback=callback_url,
        )

        now = datetime.now(tz=timezone.utc)
        record = CallSessionRecord(
            call_id=f"call_{uuid.uuid4().hex[:12]}",
            clinic_id=clinic.clinic_id,
            exotel_call_sid=exotel_res.exotel_call_sid,
            caller_number=tel_settings.exotel_phone_number,
            destination_number=request.to_number,
            call_direction="OUTBOUND",
            call_status="INITIATED",
            session_id=f"tel_{uuid.uuid4().hex[:12]}",
            started_at=now,
            created_at=now,
            updated_at=now,
        )
        saved, _ = self._call_repo.create_call_if_not_exists(record)
        self._logger.info(
            "Outbound call initiated (clinic=%s, call_id=%s, purpose=%s)",
            clinic.clinic_id,
            saved.call_id,
            request.purpose,
        )
        return saved

    async def transfer_to_human(self, request: TransferCallRequest) -> CallSessionRecord:
        """Transfer an active call to the clinic's configured staff_transfer_number."""
        clinic = self._clinic_repo.get_clinic(request.clinic_id)
        tel_settings = self._call_repo.get_settings(clinic.clinic_id)
        if tel_settings is None or not tel_settings.staff_transfer_number:
            raise ConfigurationError(
                "No staff_transfer_number is configured for this clinic."
            )

        call = self._call_repo.get_by_id(clinic.clinic_id, request.call_id)
        now = datetime.now(tz=timezone.utc)
        self._call_repo.update_transfer_status(
            clinic.clinic_id,
            call.call_id,
            transfer_status="REQUESTED",
            now=now,
        )

        try:
            await self._provider.connect_call(
                from_number=tel_settings.staff_transfer_number,
                to_number=call.caller_number,
                caller_id=tel_settings.exotel_phone_number,
            )
        except AppError as exc:
            self._call_repo.update_transfer_status(
                clinic.clinic_id,
                call.call_id,
                transfer_status="FAILED",
                error=exc.message,
                now=datetime.now(tz=timezone.utc),
            )
            raise

        return self._call_repo.update_transfer_status(
            clinic.clinic_id,
            call.call_id,
            transfer_status="INITIATED",
            now=datetime.now(tz=timezone.utc),
        )

    def list_call_history(self, clinic_id: str) -> list[CallHistoryItem]:
        """Return clinic-scoped call history with masked caller numbers."""
        clinic = self._clinic_repo.get_clinic(clinic_id)
        records = self._call_repo.list_for_clinic(clinic.clinic_id)
        return [
            CallHistoryItem(
                call_id=r.call_id,
                clinic_id=r.clinic_id,
                exotel_call_sid=r.exotel_call_sid,
                masked_caller_number=mask_phone_number(r.caller_number),
                destination_number=r.destination_number,
                call_direction=r.call_direction,
                call_status=r.call_status,
                duration_seconds=r.duration_seconds,
                transfer_status=r.transfer_status,
                last_error=r.last_error,
                started_at=r.started_at,
            )
            for r in records
        ]

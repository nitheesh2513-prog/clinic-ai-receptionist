"""Exotel inbound/outbound telephony, WebSocket media stream, and call history routes."""

import base64
import hmac

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, status

from app.api.dependencies import (
    get_app_settings,
    get_call_session_repository,
    get_clinic_repository,
    get_conversation_manager,
    get_stt_service,
    get_telephony_service,
    get_tts_service,
)
from app.auth.tts_guard import verify_tts_access
from app.core.config import Settings
from app.core.exceptions import ConfigurationError
from app.schemas.telephony import (
    CallHistoryItem,
    CallSessionRecord,
    ClinicTelephonySettings,
    ClinicTelephonySettingsUpdate,
    InboundWebhookResponse,
    OutboundCallRequest,
    TransferCallRequest,
)
from app.services.call_session_repository import CallSessionRepository
from app.services.clinic_repository import ClinicRepository
from app.services.telephony_service import TelephonyService
from app.voice.exotel_stream import ExotelMediaBridge

router = APIRouter(tags=["Telephony"])


def verify_exotel_webhook(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> None:
    """Validate Exotel webhook requests using EXOTEL_WEBHOOK_SECRET."""
    secret = (
        settings.EXOTEL_WEBHOOK_SECRET.get_secret_value().strip()
        if settings.EXOTEL_WEBHOOK_SECRET
        else ""
    )
    if not secret:
        if settings.ENVIRONMENT not in ("development", "test"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="EXOTEL_WEBHOOK_SECRET is required outside development.",
            )
        return

    provided = (
        request.headers.get("X-Exotel-Token", "").strip()
        or request.query_params.get("token", "").strip()
    )
    if not provided or not hmac.compare_digest(provided, secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Exotel webhook authentication token.",
        )


async def _extract_webhook_params(request: Request) -> dict[str, str]:
    content_type = request.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        body = await request.json()
        return {str(k): str(v) for k, v in body.items() if v is not None}
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        return {str(k): str(v) for k, v in form.items()}
    return {str(k): str(v) for k, v in request.query_params.items()}


@router.post(
    "/telephony/exotel/inbound",
    response_model=InboundWebhookResponse,
    summary="Handle incoming Exotel call webhook",
    dependencies=[Depends(verify_exotel_webhook)],
)
async def exotel_inbound_webhook(
    request: Request,
    telephony: TelephonyService = Depends(get_telephony_service),
) -> InboundWebhookResponse:
    """Receive Exotel incoming call webhook, identify clinic, and create call session."""
    params = await _extract_webhook_params(request)
    call_sid = params.get("CallSid") or params.get("call_sid") or ""
    from_num = params.get("From") or params.get("CallFrom") or params.get("from") or ""
    to_num = params.get("To") or params.get("CallTo") or params.get("to") or ""
    return telephony.handle_inbound_webhook(
        exotel_call_sid=call_sid,
        from_number=from_num,
        to_number=to_num,
    )


@router.post(
    "/telephony/exotel/status",
    summary="Handle Exotel call status callback",
    dependencies=[Depends(verify_exotel_webhook)],
)
async def exotel_status_callback(
    request: Request,
    telephony: TelephonyService = Depends(get_telephony_service),
) -> dict[str, object]:
    """Receive Exotel StatusCallback and update call session state idempotently."""
    params = await _extract_webhook_params(request)
    call_sid = params.get("CallSid") or params.get("call_sid") or ""
    raw_status = params.get("Status") or params.get("status") or "failed"
    duration_raw = params.get("ConversationDuration") or params.get("Duration")
    duration = int(duration_raw) if duration_raw and duration_raw.isdigit() else None
    updated = telephony.handle_status_callback(
        exotel_call_sid=call_sid,
        raw_status=raw_status,
        duration_seconds=duration,
    )
    return {"updated": updated is not None, "call_sid": call_sid}


@router.websocket("/telephony/exotel/stream")
async def exotel_voicebot_stream(websocket: WebSocket) -> None:
    """Bidirectional Exotel Voicebot WebSocket media stream."""
    settings: Settings = websocket.app.state.settings
    secret = (
        settings.EXOTEL_WEBHOOK_SECRET.get_secret_value().strip()
        if settings.EXOTEL_WEBHOOK_SECRET
        else ""
    )
    if secret:
        provided = (
            websocket.headers.get("X-Exotel-Webhook-Secret", "").strip()
            or websocket.query_params.get("token", "").strip()
        )
        basic_ok = False
        auth_header = websocket.headers.get("Authorization", "")
        if auth_header.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(auth_header[6:].strip()).decode("utf-8")
                api_key = (
                    settings.EXOTEL_API_KEY.get_secret_value().strip()
                    if settings.EXOTEL_API_KEY
                    else ""
                )
                api_tok = (
                    settings.EXOTEL_API_TOKEN.get_secret_value().strip()
                    if settings.EXOTEL_API_TOKEN
                    else ""
                )
                if api_key and api_tok and hmac.compare_digest(decoded, f"{api_key}:{api_tok}"):
                    basic_ok = True
            except Exception:
                basic_ok = False
        if not basic_ok and (not provided or not hmac.compare_digest(provided, secret)):
            await websocket.close(code=1008)
            return

    clinic_repo = websocket.app.state.clinic_repository
    call_repo = websocket.app.state.call_session_repository
    conv_store = websocket.app.state.conversation_store

    from app.api.dependencies import (
        get_availability_service,
        get_booking_service,
        get_clinic_knowledge_service,
        get_notification_scheduler,
        get_patient_service,
    )
    from app.integrations.fish_audio.client import FishAudioTTSClient
    from app.integrations.llm.gemini_client import GeminiLLMClient
    from app.integrations.stt.sarvam_client import SarvamSTTClient
    from app.integrations.telephony.exotel_client import ExotelClient
    from app.services.stt_service import STTService
    from app.services.tts_service import TTSService
    from app.conversation.manager import ConversationManager

    notif_repo = websocket.app.state.notification_repository
    appt_repo = websocket.app.state.appointment_repository
    patient_repo = websocket.app.state.patient_repository

    knowledge = get_clinic_knowledge_service(clinic_repo)
    avail = get_availability_service(clinic_repo, appt_repo)
    scheduler = get_notification_scheduler(clinic_repo, notif_repo)
    booking = get_booking_service(clinic_repo, appt_repo, avail, patient_repo, scheduler)
    patient_svc = get_patient_service(clinic_repo, patient_repo, appt_repo)

    bridge = ExotelMediaBridge(
        stt_service=STTService(SarvamSTTClient(settings), settings),
        conversation_manager=ConversationManager(
            llm_provider=GeminiLLMClient(settings),
            store=conv_store,
            settings=settings,
            knowledge_service=knowledge,
            availability_service=avail,
            booking_service=booking,
            patient_service=patient_svc,
        ),
        tts_service=TTSService(FishAudioTTSClient(settings), settings),
        telephony_service=TelephonyService(
            clinic_repo=clinic_repo,
            call_repo=call_repo,
            telephony_provider=ExotelClient(settings),
            settings=settings,
        ),
    )
    await bridge.handle_websocket(websocket)


@router.post(
    "/telephony/exotel/outbound",
    response_model=CallSessionRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate a consented outbound call via Exotel",
    dependencies=[Depends(verify_tts_access)],
)
async def initiate_outbound_call(
    payload: OutboundCallRequest,
    telephony: TelephonyService = Depends(get_telephony_service),
) -> CallSessionRecord:
    """Initiate a single consented outbound call for confirmation, reminder, or callback."""
    return await telephony.initiate_outbound_call(payload)


@router.post(
    "/telephony/exotel/transfer",
    response_model=CallSessionRecord,
    summary="Transfer an active call to clinic staff",
    dependencies=[Depends(verify_tts_access)],
)
async def transfer_call_to_human(
    payload: TransferCallRequest,
    telephony: TelephonyService = Depends(get_telephony_service),
) -> CallSessionRecord:
    """Transfer call to the clinic's configured staff_transfer_number."""
    return await telephony.transfer_to_human(payload)


@router.get(
    "/clinics/{clinic_id}/calls",
    response_model=list[CallHistoryItem],
    summary="List clinic call history",
    dependencies=[Depends(verify_tts_access)],
)
def list_clinic_calls(
    clinic_id: str,
    telephony: TelephonyService = Depends(get_telephony_service),
) -> list[CallHistoryItem]:
    """Return call history scoped strictly to clinic_id with masked caller numbers."""
    return telephony.list_call_history(clinic_id)


@router.get(
    "/clinics/{clinic_id}/calls/{call_id}",
    response_model=CallSessionRecord,
    summary="Get a single call session within a clinic",
    dependencies=[Depends(verify_tts_access)],
)
def get_clinic_call(
    clinic_id: str,
    call_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    call_repo: CallSessionRepository = Depends(get_call_session_repository),
) -> CallSessionRecord:
    """Return call session details scoped strictly to clinic_id."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return call_repo.get_by_id(clinic.clinic_id, call_id)


@router.get(
    "/clinics/{clinic_id}/telephony/settings",
    response_model=ClinicTelephonySettings,
    summary="Get clinic telephony settings",
    dependencies=[Depends(verify_tts_access)],
)
def get_clinic_telephony_settings(
    clinic_id: str,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    call_repo: CallSessionRepository = Depends(get_call_session_repository),
) -> ClinicTelephonySettings:
    """Return Exotel telephony settings for clinic_id."""
    clinic = clinic_repo.get_clinic(clinic_id)
    cfg = call_repo.get_settings(clinic.clinic_id)
    if cfg is None:
        raise ConfigurationError(f"Telephony is not configured for clinic '{clinic.clinic_id}'.")
    return cfg


@router.put(
    "/clinics/{clinic_id}/telephony/settings",
    response_model=ClinicTelephonySettings,
    summary="Create or update clinic telephony settings",
    dependencies=[Depends(verify_tts_access)],
)
def upsert_clinic_telephony_settings(
    clinic_id: str,
    payload: ClinicTelephonySettingsUpdate,
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    call_repo: CallSessionRepository = Depends(get_call_session_repository),
) -> ClinicTelephonySettings:
    """Configure Exotel phone number and transfer settings for clinic_id."""
    clinic = clinic_repo.get_clinic(clinic_id)
    return call_repo.upsert_settings(clinic.clinic_id, payload)

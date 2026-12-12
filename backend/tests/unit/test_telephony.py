"""Unit tests for ExotelClient, TelephonyService, and ExotelMediaBridge."""

import base64
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.core.exceptions import (
    CallSessionNotFoundError,
    ConfigurationError,
    InputValidationError,
    SlotUnavailableError,
    TelephonyAuthenticationError,
    TelephonyTimeoutError,
    TelephonyUnavailableError,
)
from app.integrations.llm.base import LLMResponse
from app.integrations.telephony.exotel_client import ExotelCallResult, ExotelClient
from app.schemas.clinic import ClinicConfig
from app.schemas.telephony import (
    ClinicTelephonySettingsUpdate,
    OutboundCallRequest,
    TransferCallRequest,
)
from app.services.call_session_repository import InMemoryCallSessionRepository
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.stt_service import STTService
from app.services.telephony_service import TelephonyService
from app.services.tts_service import TTSService
from app.voice.exotel_stream import (
    ExotelMediaBridge,
    chunk_pcm_for_exotel,
    pcm_to_wav_bytes,
)
from app.voice.stt_base import STTResult
from app.voice.tts_base import TTSResult


def _exotel_settings(**overrides) -> Settings:
    defaults = {
        "_env_file": None,
        "EXOTEL_ACCOUNT_SID": "exotel-sid-123",
        "EXOTEL_API_KEY": "exotel-key",
        "EXOTEL_API_TOKEN": "exotel-token",
        "EXOTEL_SUBDOMAIN": "api.in.exotel.com",
        "EXOTEL_WEBHOOK_BASE_URL": "https://clinic.example.com",
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.anyio
async def test_exotel_client_connect_and_error_mapping() -> None:
    """Verify ExotelClient Basic Auth, Calls/connect payload, and error mapping."""
    captured: dict = {}

    def ok_handler(req: httpx.Request) -> httpx.Response:
        captured["url"] = str(req.url)
        captured["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={"Call": {"Sid": "CA_EXO_001", "Status": "in-progress"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as http:
        client = ExotelClient(_exotel_settings(), http_client=http)
        res = await client.connect_call(
            from_number="08030001111",
            to_number="+919876543210",
            caller_id="08030001111",
        )
    assert captured["url"] == "https://api.in.exotel.com/v1/Accounts/exotel-sid-123/Calls/connect.json"
    assert captured["auth"].startswith("Basic ")
    assert res.exotel_call_sid == "CA_EXO_001"

    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(401))) as c1:
        with pytest.raises(TelephonyAuthenticationError):
            await ExotelClient(_exotel_settings(), http_client=c1).connect_call(
                from_number="080", to_number="+919876543210", caller_id="080"
            )

    def raise_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(raise_timeout)) as c2:
        with pytest.raises(TelephonyTimeoutError):
            await ExotelClient(_exotel_settings(), http_client=c2).connect_call(
                from_number="080", to_number="+919876543210", caller_id="080"
            )

    with pytest.raises(ConfigurationError):
        await ExotelClient(_exotel_settings(EXOTEL_API_KEY=None)).connect_call(
            from_number="080", to_number="+919876543210", caller_id="080"
        )


class _MockTelephonyProvider:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.counter = 0

    async def connect_call(self, **kwargs) -> ExotelCallResult:
        if self.fail:
            raise TelephonyUnavailableError("Exotel down")
        self.counter += 1
        return ExotelCallResult(exotel_call_sid=f"CA_OUT_{self.counter}", status="initiated")

    async def health_check(self) -> bool:
        return True


def _setup_telephony(fail_provider: bool = False):
    clinic_repo = InMemoryClinicRepository(
        [
            ClinicConfig(clinic_id="clinic-a", name="Alpha Clinic"),
            ClinicConfig(clinic_id="clinic-b", name="Beta Clinic"),
        ]
    )
    call_repo = InMemoryCallSessionRepository()
    call_repo.upsert_settings(
        "clinic-a",
        ClinicTelephonySettingsUpdate(
            exotel_phone_number="08030001111",
            inbound_enabled=True,
            outbound_enabled=True,
            staff_transfer_number="+919800000001",
        ),
    )
    call_repo.upsert_settings(
        "clinic-b",
        ClinicTelephonySettingsUpdate(
            exotel_phone_number="08030002222",
            inbound_enabled=True,
            outbound_enabled=False,
            staff_transfer_number=None,
        ),
    )
    svc = TelephonyService(
        clinic_repo=clinic_repo,
        call_repo=call_repo,
        telephony_provider=_MockTelephonyProvider(fail=fail_provider),
        settings=_exotel_settings(),
    )
    return svc, call_repo


def test_inbound_dedup_concurrent_calls_and_status_updates() -> None:
    """Verify clinic mapping, duplicate CallSid dedup, concurrent callers, and status updates."""
    svc, call_repo = _setup_telephony()

    r1 = svc.handle_inbound_webhook(
        exotel_call_sid="CA_IN_1",
        from_number="+919876543210",
        to_number="08030001111",
    )
    r2 = svc.handle_inbound_webhook(
        exotel_call_sid="CA_IN_1",
        from_number="+919876543210",
        to_number="08030001111",
    )
    assert r1.clinic_id == "clinic-a"
    assert r1.deduplicated is False
    assert r2.deduplicated is True
    assert r2.call_id == r1.call_id

    # Concurrent inbound callers get distinct call_id & session_id
    def place_inbound(idx: int):
        return svc.handle_inbound_webhook(
            exotel_call_sid=f"CA_CONC_{idx}",
            from_number=f"+91987654320{idx}",
            to_number="08030001111",
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(place_inbound, range(4)))
    assert len({r.session_id for r in results}) == 4

    # Status callback updates call
    updated = svc.handle_status_callback(
        exotel_call_sid="CA_IN_1", raw_status="completed", duration_seconds=45
    )
    assert updated is not None
    assert updated.call_status == "COMPLETED"
    assert updated.duration_seconds == 45

    # Cross-clinic isolation
    with pytest.raises(CallSessionNotFoundError):
        call_repo.get_by_id("clinic-b", r1.call_id)


@pytest.mark.anyio
async def test_outbound_consent_dedup_and_transfer_handling() -> None:
    """Verify outbound consent/DND, duplicate prevention, transfer success, and failure."""
    svc, call_repo = _setup_telephony()

    # Missing consent fails
    with pytest.raises(InputValidationError, match="consent_verified"):
        await svc.initiate_outbound_call(
            OutboundCallRequest(
                clinic_id="clinic-a",
                to_number="9876543210",
                purpose="reminder",
                consent_verified=False,
                dnd_checked=True,
            )
        )

    out = await svc.initiate_outbound_call(
        OutboundCallRequest(
            clinic_id="clinic-a",
            to_number="9876543210",
            purpose="reminder",
            consent_verified=True,
            dnd_checked=True,
        )
    )
    assert out.call_direction == "OUTBOUND"

    # Duplicate active outbound call prevented
    with pytest.raises(SlotUnavailableError):
        await svc.initiate_outbound_call(
            OutboundCallRequest(
                clinic_id="clinic-a",
                to_number="+919876543210",
                purpose="reminder",
                consent_verified=True,
                dnd_checked=True,
            )
        )

    # Human handoff succeeds for clinic-a
    transferred = await svc.transfer_to_human(
        TransferCallRequest(clinic_id="clinic-a", call_id=out.call_id)
    )
    assert transferred.transfer_status == "INITIATED"

    # Clinic B has no staff_transfer_number
    in_b = svc.handle_inbound_webhook(
        exotel_call_sid="CA_B_1",
        from_number="+919876543219",
        to_number="08030002222",
    )
    with pytest.raises(ConfigurationError, match="staff_transfer_number"):
        await svc.transfer_to_human(
            TransferCallRequest(clinic_id="clinic-b", call_id=in_b.call_id)
        )

    # Failed transfer updates transfer_status='FAILED'
    failing_svc, failing_repo = _setup_telephony(fail_provider=True)
    in_a = failing_svc.handle_inbound_webhook(
        exotel_call_sid="CA_FAIL_1",
        from_number="+919876543210",
        to_number="08030001111",
    )
    with pytest.raises(TelephonyUnavailableError):
        await failing_svc.transfer_to_human(
            TransferCallRequest(clinic_id="clinic-a", call_id=in_a.call_id)
        )
    assert failing_repo.get_by_id("clinic-a", in_a.call_id).transfer_status == "FAILED"


@pytest.mark.anyio
async def test_media_bridge_pcm_helpers_and_error_fallbacks() -> None:
    """Verify WAV wrapping, 320-byte chunk alignment, multilingual flow, and STT/LLM fallbacks."""
    wav = pcm_to_wav_bytes(b"\x01\x00" * 160, sample_rate=8000)
    assert wav[:4] == b"RIFF"

    chunks = chunk_pcm_for_exotel(b"\x01" * 500, chunk_size=320)
    assert len(chunks) == 2
    assert len(base64.b64decode(chunks[0])) % 320 == 0
    assert len(base64.b64decode(chunks[1])) % 320 == 0

    class _MockSTT:
        def __init__(self, text: str = "Vanakkam!", fail: bool = False) -> None:
            self.text = text
            self.fail = fail

        async def transcribe(self, *args, **kwargs) -> STTResult:
            if self.fail:
                raise RuntimeError("STT down")
            return STTResult(
                text=self.text,
                language_code="ta-IN",
                provider="sarvam",
                model="saaras:v4",
                mode="codemix",
            )

        async def health_check(self) -> bool:
            return True

    class _MockLLM:
        def __init__(self, fail: bool = False) -> None:
            self.fail = fail

        async def generate(self, *args, **kwargs) -> LLMResponse:
            if self.fail:
                raise RuntimeError("Gemini timeout")
            return LLMResponse(text="Vanakkam! Epdi help pannalaam?", provider="gemini", model="m")

        async def health_check(self) -> bool:
            return True

    class _MockTTS:
        async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
            return TTSResult(
                audio_bytes=b"\x00" * 640,
                content_type="audio/pcm",
                audio_format="pcm",
                sample_rate=8000,
                provider="fish_audio",
                model="s2.1-pro",
                voice_id=None,
                language=language,
                text_length=len(text),
                latency_ms=5.0,
            )

        async def health_check(self) -> bool:
            return True

    svc, _ = _setup_telephony()
    settings = _exotel_settings()

    # Success
    bridge_ok = ExotelMediaBridge(
        stt_service=STTService(_MockSTT(), settings),
        conversation_manager=ConversationManager(_MockLLM(), InMemoryConversationStore(), settings),
        tts_service=TTSService(_MockTTS(), settings),
        telephony_service=svc,
    )
    reply, _ = await bridge_ok.process_utterance(
        clinic_id="clinic-a", session_id="s1", pcm_bytes=b"\x01\x00" * 160
    )
    assert "Vanakkam" in reply

    # STT failure fallback
    bridge_stt_err = ExotelMediaBridge(
        stt_service=STTService(_MockSTT(fail=True), settings),
        conversation_manager=ConversationManager(_MockLLM(), InMemoryConversationStore(), settings),
        tts_service=TTSService(_MockTTS(), settings),
        telephony_service=svc,
    )
    reply_stt_err, _ = await bridge_stt_err.process_utterance(
        clinic_id="clinic-a", session_id="s2", pcm_bytes=b"\x01\x00" * 160
    )
    assert "repeat" in reply_stt_err.lower()

    # LLM failure fallback
    bridge_llm_err = ExotelMediaBridge(
        stt_service=STTService(_MockSTT(), settings),
        conversation_manager=ConversationManager(_MockLLM(fail=True), InMemoryConversationStore(), settings),
        tts_service=TTSService(_MockTTS(), settings),
        telephony_service=svc,
    )
    reply_llm_err, _ = await bridge_llm_err.process_utterance(
        clinic_id="clinic-a", session_id="s3", pcm_bytes=b"\x01\x00" * 160
    )
    assert "clinic staff" in reply_llm_err.lower()

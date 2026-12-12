"""Integration tests for Exotel telephony routes, webhooks, and call history isolation."""

import base64
import json

from fastapi.testclient import TestClient

from app.api.dependencies import get_telephony_service
from app.core.config import Settings
from app.integrations.telephony.exotel_client import ExotelCallResult
from app.main import create_application
from app.schemas.clinic import ClinicConfig
from app.services.telephony_service import TelephonyService


class _MockExotelProvider:
    async def connect_call(self, **kwargs) -> ExotelCallResult:
        return ExotelCallResult(exotel_call_sid="CA_MOCK_999", status="initiated")

    async def health_check(self) -> bool:
        return True


def _make_client(webhook_secret: str | None = None) -> TestClient:
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="test",
        EXOTEL_WEBHOOK_SECRET=webhook_secret,
    )
    app = create_application(settings=settings)
    app.state.clinic_repository.upsert_clinic(
        ClinicConfig(clinic_id="clinic-a", name="Alpha Clinic")
    )
    app.state.clinic_repository.upsert_clinic(
        ClinicConfig(clinic_id="clinic-b", name="Beta Clinic")
    )

    app.dependency_overrides[get_telephony_service] = lambda: TelephonyService(
        clinic_repo=app.state.clinic_repository,
        call_repo=app.state.call_session_repository,
        telephony_provider=_MockExotelProvider(),
        settings=settings,
    )
    return TestClient(app)


def test_inbound_webhook_auth_status_and_call_history_isolation() -> None:
    """Verify webhook auth, inbound call creation, status update, and clinic isolation."""
    with _make_client(webhook_secret="exo-secret") as client:
        # Configure clinic-a telephony
        cfg_resp = client.put(
            "/api/v1/clinics/clinic-a/telephony/settings",
            json={
                "exotel_phone_number": "08030001111",
                "inbound_enabled": True,
                "outbound_enabled": True,
                "staff_transfer_number": "+919800000001",
            },
        )
        assert cfg_resp.status_code == 200

        # Invalid webhook auth rejected
        bad_auth = client.post(
            "/api/v1/telephony/exotel/inbound",
            data={"CallSid": "CA_1", "From": "+919876543210", "To": "08030001111"},
        )
        assert bad_auth.status_code == 401

        # Valid inbound webhook
        ok_in = client.post(
            "/api/v1/telephony/exotel/inbound",
            data={"CallSid": "CA_1", "From": "+919876543210", "To": "08030001111"},
            headers={"X-Exotel-Token": "exo-secret"},
        )
        assert ok_in.status_code == 200
        call_id = ok_in.json()["call_id"]
        assert ok_in.json()["clinic_id"] == "clinic-a"

        # Status callback
        st_resp = client.post(
            "/api/v1/telephony/exotel/status",
            data={"CallSid": "CA_1", "Status": "completed", "ConversationDuration": "32"},
            headers={"X-Exotel-Token": "exo-secret"},
        )
        assert st_resp.status_code == 200
        assert st_resp.json()["updated"] is True

        # Call history returns masked caller number
        hist_a = client.get("/api/v1/clinics/clinic-a/calls")
        assert hist_a.status_code == 200
        assert len(hist_a.json()) == 1
        assert hist_a.json()[0]["masked_caller_number"].endswith("3210")

        # Clinic B cannot view Clinic A's call
        assert client.get(f"/api/v1/clinics/clinic-b/calls/{call_id}").status_code == 404
        assert client.get("/api/v1/clinics/clinic-b/calls").json() == []


def test_exotel_websocket_connect_and_stop() -> None:
    """Verify Exotel Voicebot WebSocket handles connected, start, media, and stop."""
    with _make_client() as client:
        with client.websocket_connect("/api/v1/telephony/exotel/stream?clinic_id=clinic-a") as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(
                json.dumps(
                    {
                        "event": "start",
                        "stream_sid": "MZ_1",
                        "start": {"call_sid": "CA_WS_1", "media_format": {"sample_rate": 8000}},
                    }
                )
            )
            # Greeting TTS fallback emits mark frame when Fish Audio is mocked/unconfigured
            msg = json.loads(ws.receive_text())
            assert msg["event"] in ("media", "mark")
            ws.send_text(
                json.dumps(
                    {
                        "event": "media",
                        "stream_sid": "MZ_1",
                        "media": {"payload": base64.b64encode(b"\x00" * 320).decode("ascii")},
                    }
                )
            )
            ws.send_text(json.dumps({"event": "stop", "stream_sid": "MZ_1"}))


def test_exotel_websocket_auth_header_basic_and_clear_dtmf() -> None:
    """Verify Exotel WebSocket accepts header/Basic auth and handles clear/dtmf events."""
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect
    import pytest

    from app.core.config import Settings
    from app.main import create_application

    settings = Settings(
        _env_file=None,
        ENVIRONMENT="test",
        EXOTEL_WEBHOOK_SECRET="ws-secret",
        EXOTEL_API_KEY="exo-key",
        EXOTEL_API_TOKEN="exo-tok",
    )
    app = create_application(settings)
    with TestClient(app) as client:
        # Unauthenticated WebSocket rejected with 1008
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/api/v1/telephony/exotel/stream"):
                pass

        # Header auth + sample-rate=16000 + clear/dtmf accepted
        with client.websocket_connect(
            "/api/v1/telephony/exotel/stream?clinic_id=clinic-a&sample-rate=16000",
            headers={"X-Exotel-Webhook-Secret": "ws-secret"},
        ) as ws:
            ws.send_text(json.dumps({"event": "connected"}))
            ws.send_text(json.dumps({"event": "start", "stream_sid": "MZ_2", "start": {"call_sid": "CA_WS_2"}}))
            msg = json.loads(ws.receive_text())
            assert msg["event"] in ("media", "mark")
            ws.send_text(json.dumps({"event": "dtmf", "dtmf": {"digit": "1"}}))
            ws.send_text(json.dumps({"event": "clear", "stream_sid": "MZ_2"}))
            ws.send_text(json.dumps({"event": "stop", "stream_sid": "MZ_2"}))

        # HTTP Basic Auth (EXOTEL_API_KEY:EXOTEL_API_TOKEN) accepted
        basic_creds = base64.b64encode(b"exo-key:exo-tok").decode("ascii")
        with client.websocket_connect(
            "/api/v1/telephony/exotel/stream?clinic_id=clinic-a",
            headers={"Authorization": f"Basic {basic_creds}"},
        ) as ws:
            ws.send_text(json.dumps({"event": "stop", "stream_sid": "MZ_3"}))


def test_fish_audio_pcm_override_for_exotel() -> None:
    """Verify FishAudioTTSClient respects per-call pcm/8000Hz override for Exotel."""
    from app.core.config import Settings
    from app.integrations.fish_audio.client import FishAudioTTSClient

    settings = Settings(
        _env_file=None,
        ENVIRONMENT="test",
        FISH_AUDIO_OUTPUT_FORMAT="mp3",
        FISH_AUDIO_SAMPLE_RATE=44100,
    )
    client = FishAudioTTSClient(settings)
    payload = client._build_payload("Hello", output_format="pcm", sample_rate=8000)
    assert payload["format"] == "pcm"
    assert payload["sample_rate"] == 8000

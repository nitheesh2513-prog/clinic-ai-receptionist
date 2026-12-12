"""Integration tests for clinic API routes and Phase 2+3+4 end-to-end flow."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_conversation_manager, get_stt_service, get_tts_service
from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.integrations.llm.base import LLMResponse
from app.main import create_application
from app.schemas.clinic import (
    ClinicConfig,
    ClinicDoctorItem,
    ClinicServiceItem,
    OperatingHoursEntry,
    ReceptionistPersonalityConfig,
)
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.stt_service import STTService
from app.services.tts_service import TTSService
from app.voice.stt_base import STTResult
from app.voice.tts_base import TTSResult


class _CapturingMockLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, messages, *, system_prompt: str, tools=None) -> LLMResponse:
        self.prompts.append(system_prompt)
        return LLMResponse(
            text="Our clinic opens at 09:00 AM on Monday.",
            provider="gemini",
            model="gemini-2.5-flash",
            latency_ms=8.0,
        )

    async def health_check(self) -> bool:
        return True


class _MockSTT:
    async def transcribe(self, audio_bytes: bytes, **kwargs) -> STTResult:
        return STTResult(
            text="Clinic eppo open aagum?",
            language_code="ta-IN",
            provider="sarvam",
            model="saaras:v4",
            mode="codemix",
            request_id="req-stt-4",
            latency_ms=10.0,
        )

    async def health_check(self) -> bool:
        return True


class _MockTTS:
    async def synthesize(self, text: str, language: str = "ta-en") -> TTSResult:
        return TTSResult(
            audio_bytes=b"ID3-clinic-grounded-audio",
            content_type="audio/mpeg",
            audio_format="mp3",
            sample_rate=44100,
            provider="fish_audio",
            model="s2.1-pro",
            voice_id=None,
            language=language,
            text_length=len(text),
            latency_ms=12.0,
        )

    async def health_check(self) -> bool:
        return True


def _sample_clinic_payload(clinic_id: str, name: str, doctor: str) -> dict:
    return ClinicConfig(
        clinic_id=clinic_id,
        name=name,
        city="Chennai",
        operating_hours=[
            OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="18:00")
        ],
        services=[
            ClinicServiceItem(name="General Checkup", speciality="General", consultation_fee="INR 400")
        ],
        doctors=[
            ClinicDoctorItem(doctor_id="d1", name=doctor, speciality="General", languages_spoken=["ta", "en"])
        ],
        personality=ReceptionistPersonalityConfig(receptionist_name=f"AI-{clinic_id}"),
    ).model_dump()


def _make_client():
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)
    repo = InMemoryClinicRepository()
    store = InMemoryConversationStore(max_history_messages=20)
    app.state.clinic_repository = repo
    app.state.conversation_store = store
    llm = _CapturingMockLLM()
    knowledge_svc = ClinicKnowledgeService(repository=repo)

    app.dependency_overrides[get_conversation_manager] = lambda: ConversationManager(
        llm_provider=llm,
        store=store,
        settings=settings,
        knowledge_service=knowledge_svc,
    )
    app.dependency_overrides[get_stt_service] = lambda: STTService(provider=_MockSTT(), settings=settings)
    app.dependency_overrides[get_tts_service] = lambda: TTSService(provider=_MockTTS(), settings=settings)
    return TestClient(app), llm


def test_clinic_crud_and_knowledge_endpoints() -> None:
    """Verify clinic config upsert and isolated profile/services/doctors/query endpoints."""
    client, _ = _make_client()
    with client:
        r_put = client.put(
            "/api/v1/clinics/clinic-one/config",
            json=_sample_clinic_payload("clinic-one", "One Care Clinic", "Dr. Aravind"),
        )
        assert r_put.status_code == 200

        assert client.get("/api/v1/clinics/clinic-one/profile").status_code == 200
        assert client.get("/api/v1/clinics/clinic-one/services").json()[0]["name"] == "General Checkup"
        assert client.get("/api/v1/clinics/clinic-one/doctors").json()[0]["name"] == "Dr. Aravind"
        assert client.get("/api/v1/clinics/clinic-one/knowledge").json()["name"] == "One Care Clinic"

        q_resp = client.post(
            "/api/v1/clinics/clinic-one/knowledge/query",
            json={"query": "What is the consultation fee?"},
        )
        assert q_resp.status_code == 200
        assert "INR 400" in str(q_resp.json()["facts"])

        # Unknown clinic returns 404
        assert client.get("/api/v1/clinics/unknown-clinic/profile").status_code == 404


def test_conversation_uses_isolated_clinic_knowledge_and_voice_pipeline() -> None:
    """Verify Clinic A vs B prompt isolation and Phase 2+3+4 STT->Knowledge->LLM->TTS flow."""
    client, llm = _make_client()
    with client:
        client.put(
            "/api/v1/clinics/clinic-a/config",
            json=_sample_clinic_payload("clinic-a", "Clinic Alpha", "Dr. Alpha"),
        )
        client.put(
            "/api/v1/clinics/clinic-b/config",
            json=_sample_clinic_payload("clinic-b", "Clinic Beta", "Dr. Beta"),
        )

        # Phase 2 STT
        stt_resp = client.post(
            "/api/v1/voice/stt",
            files={"file": ("q.wav", b"RIFF-data", "audio/wav")},
            data={"language": "ta-en"},
        )
        assert stt_resp.status_code == 200

        # Phase 3 + Phase 4 Conversation grounded in Clinic A
        conv_a = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "sess-a",
                "message": stt_resp.json()["text"],
                "language": "ta-en",
            },
        )
        assert conv_a.status_code == 200
        assert "Clinic Alpha" in llm.prompts[0]
        assert "Clinic Beta" not in llm.prompts[0]

        # Conversation grounded in Clinic B
        conv_b = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-b",
                "session_id": "sess-b",
                "message": "Who are the doctors?",
                "language": "en",
            },
        )
        assert conv_b.status_code == 200
        assert "Clinic Beta" in llm.prompts[1]
        assert "Dr. Beta" in llm.prompts[1]
        assert "Dr. Alpha" not in llm.prompts[1]

        # Phase 2 TTS
        tts_resp = client.post(
            "/api/v1/voice/tts",
            json={"text": conv_a.json()["reply_text"], "language": "ta-en"},
        )
        assert tts_resp.status_code == 200
        assert tts_resp.content == b"ID3-clinic-grounded-audio"

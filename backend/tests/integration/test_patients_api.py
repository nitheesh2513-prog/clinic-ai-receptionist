"""Integration tests for patient API routes and AI receptionist patient tools."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_conversation_manager
from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.integrations.llm.base import LLMResponse, LLMToolCall
from app.main import create_application
from app.schemas.clinic import ClinicConfig
from app.services.appointment_repository import InMemoryAppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.patient_repository import InMemoryPatientRepository
from app.services.patient_service import PatientService


class _ScriptedPatientLLM:
    async def generate(self, messages, *, system_prompt: str, tools=None) -> LLMResponse:
        last = messages[-1]
        if last.role == "tool":
            return LLMResponse(
                text=f"Processed: {last.content}",
                provider="gemini",
                model="gemini-3.5-flash-lite",
            )
        txt = last.content.lower()
        if "register" in txt or "pudhu patient" in txt:
            return LLMResponse(
                text="",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="register_patient",
                        arguments={
                            "clinic_id": "clinic-a",
                            "patient_name": "Divya",
                            "phone_number": "9876543299",
                        },
                    )
                ],
            )
        if "history" in txt or "appointments" in txt:
            return LLMResponse(
                text="",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="get_patient_appointments",
                        arguments={
                            "clinic_id": "clinic-a",
                            "patient_id": "pat_123",
                            "category": "upcoming",
                        },
                    )
                ],
            )
        return LLMResponse(
            text="Vanakkam! May I know your registered mobile number?",
            provider="gemini",
            model="gemini-3.5-flash-lite",
        )

    async def health_check(self) -> bool:
        return True


def _make_client() -> TestClient:
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)

    clinic_repo = InMemoryClinicRepository(
        [
            ClinicConfig(clinic_id="clinic-a", name="Alpha Clinic"),
            ClinicConfig(clinic_id="clinic-b", name="Beta Clinic"),
        ]
    )
    appt_repo = InMemoryAppointmentRepository()
    patient_repo = InMemoryPatientRepository()
    store = InMemoryConversationStore(max_history_messages=20)

    knowledge = ClinicKnowledgeService(clinic_repo)
    avail = AvailabilityService(clinic_repo, appt_repo)
    booking = BookingService(clinic_repo, appt_repo, avail, patient_repo=patient_repo)
    patient_svc = PatientService(clinic_repo, patient_repo, appt_repo)

    app.state.clinic_repository = clinic_repo
    app.state.appointment_repository = appt_repo
    app.state.patient_repository = patient_repo
    app.state.conversation_store = store

    app.dependency_overrides[get_conversation_manager] = lambda: ConversationManager(
        llm_provider=_ScriptedPatientLLM(),
        store=store,
        settings=settings,
        knowledge_service=knowledge,
        availability_service=avail,
        booking_service=booking,
        patient_service=patient_svc,
    )
    return TestClient(app)


def test_patient_rest_endpoints_verification_and_isolation() -> None:
    """Verify patient CRUD, verification header enforcement, and clinic isolation."""
    with _make_client() as client:
        r_create = client.post(
            "/api/v1/clinics/clinic-a/patients",
            json={"patient_name": "Surya", "phone_number": "9876543210"},
        )
        assert r_create.status_code == 201
        pid = r_create.json()["patient"]["patient_id"]

        # Duplicate returns 200 EXISTING
        r_dup = client.post(
            "/api/v1/clinics/clinic-a/patients",
            json={"patient_name": "Surya", "phone_number": "+919876543210"},
        )
        assert r_dup.status_code == 200
        assert r_dup.json()["status"] == "EXISTING"

        # Search returns masked phone
        r_search = client.get("/api/v1/clinics/clinic-a/patients?patient_name=Surya")
        assert r_search.status_code == 200
        assert r_search.json()[0]["masked_phone"].endswith("3210")

        # Unverified profile & appointment history return 403
        assert client.get(f"/api/v1/clinics/clinic-a/patients/{pid}").status_code == 403
        assert (
            client.get(f"/api/v1/clinics/clinic-a/patients/{pid}/appointments").status_code
            == 403
        )

        # Verified profile & update succeed
        r_prof = client.get(
            f"/api/v1/clinics/clinic-a/patients/{pid}",
            headers={"X-Patient-Verified": "true"},
        )
        assert r_prof.status_code == 200
        assert r_prof.json()["phone_number"] == "+919876543210"

        r_patch = client.patch(
            f"/api/v1/clinics/clinic-a/patients/{pid}",
            json={"email": "surya@example.com"},
            headers={"X-Patient-Verified": "true"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["email"] == "surya@example.com"

        # Clinic B cannot access Clinic A's patient even with verified header
        assert (
            client.get(
                f"/api/v1/clinics/clinic-b/patients/{pid}",
                headers={"X-Patient-Verified": "true"},
            ).status_code
            == 404
        )


def test_multilingual_patient_conversation_and_verification_boundary() -> None:
    """Verify Tanglish registration tool and unverified history refusal in ConversationManager."""
    with _make_client() as client:
        r_reg = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "pat-sess-1",
                "message": "Naan pudhu patient, register pannanum",
                "language": "ta-en",
            },
        )
        assert r_reg.status_code == 200
        assert r_reg.json()["tool_calls_executed"][0]["name"] == "register_patient"
        assert r_reg.json()["tool_calls_executed"][0]["result"]["status"] == "CREATED"

        # Unverified caller asking for appointments is blocked by verification boundary
        r_hist = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "pat-sess-2",
                "message": "Show my upcoming appointments history",
                "language": "en",
            },
        )
        assert r_hist.status_code == 200
        assert "verification is required" in r_hist.json()["tool_calls_executed"][0]["result"]["error"].lower()

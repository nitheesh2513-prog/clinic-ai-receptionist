"""Integration tests for appointment API endpoints and conversation booking tools."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.api.dependencies import get_conversation_manager
from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.integrations.llm.base import LLMResponse, LLMToolCall
from app.main import create_application
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem, OperatingHoursEntry
from app.services.appointment_repository import InMemoryAppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import InMemoryClinicRepository


def _next_monday() -> date:
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


class _ScriptedBookingLLM:
    def __init__(self, monday_iso: str) -> None:
        self.monday_iso = monday_iso
        self.turn = 0

    async def generate(self, messages, *, system_prompt: str, tools=None) -> LLMResponse:
        self.turn += 1
        last_msg = messages[-1]
        if last_msg.role == "tool":
            return LLMResponse(
                text=f"Tool result received: {last_msg.content}",
                provider="gemini",
                model="gemini-3.5-flash-lite",
            )

        user_text = last_msg.content.lower()
        if "dentist" in user_text:
            return LLMResponse(
                text="",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="check_doctors",
                        arguments={"clinic_id": "clinic-a", "speciality": "Dentistry"},
                    )
                ],
            )
        if "slots" in user_text or "eppo" in user_text:
            return LLMResponse(
                text="",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="check_availability",
                        arguments={
                            "clinic_id": "clinic-a",
                            "doctor_id": "doc-priya",
                            "requested_date": self.monday_iso,
                        },
                    )
                ],
            )
        if "confirm" in user_text or "book pannunga" in user_text:
            return LLMResponse(
                text="",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="book_appointment",
                        arguments={
                            "clinic_id": "clinic-a",
                            "doctor_id": "doc-priya",
                            "patient_name": "Arun",
                            "patient_phone": "+919876543210",
                            "appointment_date": self.monday_iso,
                            "start_time": "10:00",
                        },
                    )
                ],
            )
        if "cross-tenant" in user_text:
            return LLMResponse(
                text="Rejected cross-tenant attempt.",
                provider="gemini",
                model="gemini-3.5-flash-lite",
                tool_calls=[
                    LLMToolCall(
                        name="check_doctors",
                        arguments={"clinic_id": "clinic-b"},
                    )
                ],
            )
        return LLMResponse(
            text="Vanakkam! Which doctor or speciality would you like?",
            provider="gemini",
            model="gemini-3.5-flash-lite",
        )

    async def health_check(self) -> bool:
        return True


def _make_client(monday_iso: str) -> TestClient:
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)

    clinic_a = ClinicConfig(
        clinic_id="clinic-a",
        name="Alpha Dental & Medical",
        operating_hours=[
            OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="13:00")
        ],
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-priya",
                name="Dr. Priya",
                speciality="Dentistry",
                working_days=["monday", "tuesday", "wednesday", "thursday", "friday", "saturday"],
                working_hours_start="10:00",
                working_hours_end="12:00",
                appointment_duration_minutes=30,
            )
        ],
    )
    clinic_b = ClinicConfig(clinic_id="clinic-b", name="Beta Clinic")

    clinic_repo = InMemoryClinicRepository([clinic_a, clinic_b])
    appt_repo = InMemoryAppointmentRepository()
    store = InMemoryConversationStore(max_history_messages=20)
    knowledge = ClinicKnowledgeService(clinic_repo)
    availability = AvailabilityService(clinic_repo, appt_repo)
    booking = BookingService(clinic_repo, appt_repo, availability)

    app.state.clinic_repository = clinic_repo
    app.state.appointment_repository = appt_repo
    app.state.conversation_store = store

    llm = _ScriptedBookingLLM(monday_iso)
    app.dependency_overrides[get_conversation_manager] = lambda: ConversationManager(
        llm_provider=llm,
        store=store,
        settings=settings,
        knowledge_service=knowledge,
        availability_service=availability,
        booking_service=booking,
    )
    return TestClient(app)


def test_appointment_rest_endpoints_and_isolation() -> None:
    """Verify availability, booking, duplicate 409, and cross-clinic 404."""
    monday_iso = _next_monday().isoformat()
    with _make_client(monday_iso) as client:
        avail = client.get(
            f"/api/v1/clinics/clinic-a/doctors/doc-priya/availability?date={monday_iso}"
        )
        assert avail.status_code == 200
        assert [s["start_time"] for s in avail.json()["available_slots"]] == [
            "10:00",
            "10:30",
            "11:00",
            "11:30",
        ]

        create_resp = client.post(
            "/api/v1/clinics/clinic-a/appointments",
            json={
                "doctor_id": "doc-priya",
                "patient_name": "Arun",
                "patient_phone": "+919876543210",
                "appointment_date": monday_iso,
                "start_time": "10:00",
            },
        )
        assert create_resp.status_code == 201
        appt_id = create_resp.json()["appointment_id"]

        # Duplicate slot returns 409
        dup_resp = client.post(
            "/api/v1/clinics/clinic-a/appointments",
            json={
                "doctor_id": "doc-priya",
                "patient_name": "Kumar",
                "patient_phone": "+919876543211",
                "appointment_date": monday_iso,
                "start_time": "10:00",
            },
        )
        assert dup_resp.status_code == 409

        # Owning clinic can fetch; clinic-b gets 404
        assert client.get(f"/api/v1/clinics/clinic-a/appointments/{appt_id}").status_code == 200
        assert client.get(f"/api/v1/clinics/clinic-b/appointments/{appt_id}").status_code == 404


def test_multilingual_conversation_booking_tools_and_tenant_guard() -> None:
    """Verify Tanglish/Tamil/English booking flow via safe tools and tenant isolation."""
    monday_iso = _next_monday().isoformat()
    with _make_client(monday_iso) as client:
        # Turn 1: Tanglish doctor check
        r1 = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "book-sess-1",
                "message": "Dentist venum",
                "language": "ta-en",
            },
        )
        assert r1.status_code == 200
        assert r1.json()["tool_calls_executed"][0]["name"] == "check_doctors"
        assert "Dr. Priya" in r1.json()["reply_text"]

        # Turn 2: Availability check
        r2 = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "book-sess-1",
                "message": "Slots eppo irukku?",
                "language": "ta-en",
            },
        )
        assert r2.status_code == 200
        assert r2.json()["tool_calls_executed"][0]["name"] == "check_availability"
        assert r2.json()["history_length"] == 4

        # Turn 3: Confirm booking
        r3 = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "book-sess-1",
                "message": "Yes, book pannunga!",
                "language": "ta-en",
            },
        )
        assert r3.status_code == 200
        tool_res = r3.json()["tool_calls_executed"][0]
        assert tool_res["name"] == "book_appointment"
        assert tool_res["result"]["booking_status"] == "CONFIRMED"

        # Turn 4: Booking same slot again fails safely without false confirmation
        r4 = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "book-sess-2",
                "message": "Yes, confirm 10:00",
                "language": "en",
            },
        )
        assert r4.status_code == 200
        assert r4.json()["tool_calls_executed"][0]["result"]["booking_status"] == "FAILED"

        # Turn 5: Cross-tenant tool attempt rejected
        r5 = client.post(
            "/api/v1/conversation/message",
            json={
                "clinic_id": "clinic-a",
                "session_id": "book-sess-3",
                "message": "cross-tenant test",
                "language": "en",
            },
        )
        assert r5.status_code == 200
        assert r5.json()["tool_calls_executed"][0]["status"] == "rejected"

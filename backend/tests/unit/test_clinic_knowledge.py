"""Unit tests for ClinicRepository, ClinicKnowledgeService, and grounded prompts."""

import pytest

from app.conversation.intents import ReceptionistIntent
from app.conversation.prompt import build_grounded_clinic_prompt
from app.core.exceptions import ClinicNotFoundError
from app.schemas.clinic import (
    ClinicConfig,
    ClinicDoctorItem,
    ClinicServiceItem,
    OperatingHoursEntry,
    ReceptionistPersonalityConfig,
)
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import InMemoryClinicRepository


def _clinic_alpha() -> ClinicConfig:
    return ClinicConfig(
        clinic_id="clinic-alpha",
        name="Alpha Multi-Speciality Clinic",
        description="Family and cardiac care clinic in Chennai.",
        address="12 Anna Salai",
        city="Chennai",
        state="Tamil Nadu",
        country="India",
        contact_phone="+91-44-0000-0001",
        operating_hours=[
            OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="20:00"),
            OperatingHoursEntry(day="sunday", is_open=False),
        ],
        weekly_holidays=["Sunday"],
        services=[
            ClinicServiceItem(
                name="Cardiology Consultation",
                description="Heart checkup",
                speciality="Cardiology",
                consultation_fee="INR 600",
                is_offered=True,
            ),
            ClinicServiceItem(
                name="General Consultation",
                description="Routine visit",
                speciality="General Medicine",
                consultation_fee=None,  # Unverified fee
                is_offered=True,
            ),
        ],
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-a1",
                name="Dr. Meenakshi",
                speciality="Cardiology",
                qualification="MD, DM",
                experience="10 years",
                languages_spoken=["ta", "en"],
                consultation_fee="INR 600",
            )
        ],
        personality=ReceptionistPersonalityConfig(
            receptionist_name="Ananya",
            tone_traits=["warm", "calm", "polite"],
            supported_languages=["ta", "ta-en", "en"],
        ),
    )


def _clinic_beta() -> ClinicConfig:
    return ClinicConfig(
        clinic_id="clinic-beta",
        name="Beta Dental & ENT Care",
        city="Coimbatore",
        services=[
            ClinicServiceItem(
                name="Dental Checkup",
                speciality="Dentistry",
                consultation_fee=None,
                is_offered=True,
            )
        ],
        doctors=[
            ClinicDoctorItem(
                doctor_id="doc-b1",
                name="Dr. Karthik",
                speciality="Dentistry",
                languages_spoken=["ta", "ta-en"],
            )
        ],
        personality=ReceptionistPersonalityConfig(
            receptionist_name="Priya",
            supported_languages=["ta", "ta-en"],
        ),
    )


def test_profile_services_doctors_and_operating_hours() -> None:
    """Verify profile, service, doctor, and operating hours retrieval."""
    repo = InMemoryClinicRepository([_clinic_alpha()])
    svc = ClinicKnowledgeService(repo)

    profile = svc.get_profile("clinic-alpha")
    assert profile.name == "Alpha Multi-Speciality Clinic"
    assert profile.city == "Chennai"

    cardio_services = svc.get_services("clinic-alpha", speciality="Cardiology")
    assert len(cardio_services) == 1
    assert cardio_services[0].consultation_fee == "INR 600"

    doctors = svc.get_doctors("clinic-alpha", speciality="Cardiology")
    assert len(doctors) == 1
    assert doctors[0].name == "Dr. Meenakshi"

    sunday_res = svc.query_knowledge("clinic-alpha", "Is the clinic open on Sunday?")
    assert "operating_hours" in sunday_res.facts
    assert sunday_res.facts["operating_hours"][0]["is_open"] is False


def test_unknown_clinic_and_missing_information() -> None:
    """Verify unknown clinic raises ClinicNotFoundError and missing fields are flagged."""
    repo = InMemoryClinicRepository([_clinic_beta()])
    svc = ClinicKnowledgeService(repo)

    with pytest.raises(ClinicNotFoundError):
        svc.get_profile("non-existent-clinic")

    timings_res = svc.query_knowledge("clinic-beta", "Clinic eppo open aagum?")
    assert "operating_hours" in timings_res.missing_fields

    fee_res = svc.query_knowledge("clinic-beta", "Consultation fee evlo?")
    assert "consultation_fee" in fee_res.missing_fields


def test_multi_clinic_isolation() -> None:
    """Verify Clinic A cannot access Clinic B's doctors, services, or identity."""
    repo = InMemoryClinicRepository([_clinic_alpha(), _clinic_beta()])
    svc = ClinicKnowledgeService(repo)

    alpha_docs = svc.get_doctors("clinic-alpha")
    beta_docs = svc.get_doctors("clinic-beta")

    assert [d.name for d in alpha_docs] == ["Dr. Meenakshi"]
    assert [d.name for d in beta_docs] == ["Dr. Karthik"]

    beta_query = svc.query_knowledge("clinic-beta", "Inga cardiologist irukangala?")
    assert "Dr. Meenakshi" not in str(beta_query.facts)


@pytest.mark.parametrize(
    ("lang", "query", "expected_topic"),
    [
        ("ta", "மருத்துவமனை நேரம் என்ன?", "operating_hours"),
        ("ta-en", "Inga cardiologist irukangala?", "doctors"),
        ("en", "Where is the clinic located?", "location"),
    ],
)
def test_multilingual_knowledge_queries_and_grounded_prompt(
    lang: str,
    query: str,
    expected_topic: str,
) -> None:
    """Verify Tamil, Tanglish, and English queries populate grounded prompt with personality."""
    cfg = _clinic_alpha()
    repo = InMemoryClinicRepository([cfg])
    svc = ClinicKnowledgeService(repo)

    knowledge = svc.query_knowledge("clinic-alpha", query)
    assert expected_topic in knowledge.matched_topics

    prompt_first = build_grounded_clinic_prompt(
        cfg, knowledge, language=lang, has_conversation_history=False
    )
    assert "Ananya" in prompt_first
    assert "Alpha Multi-Speciality Clinic" in prompt_first
    assert "NEVER diagnose" in prompt_first
    assert "108 / 112" in prompt_first

    prompt_followup = build_grounded_clinic_prompt(
        cfg, knowledge, language=lang, has_conversation_history=True
    )
    assert "do NOT repeat the initial greeting" in prompt_followup

"""Deterministic, LLM-independent Clinic Knowledge Retrieval Service."""

import re
from dataclasses import dataclass, field
from typing import Any

from app.conversation.intents import ReceptionistIntent, classify_intent
from app.core.logging import get_logger
from app.schemas.clinic import (
    ClinicConfig,
    ClinicDoctorItem,
    ClinicProfileResponse,
    ClinicServiceItem,
)
from app.services.clinic_repository import ClinicRepository

_DAY_NAMES = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


@dataclass(frozen=True, slots=True)
class KnowledgeQueryResult:
    """Structured, clinic-scoped knowledge retrieval result."""

    clinic_id: str
    query: str
    matched_topics: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    has_verified_data: bool = False


class ClinicKnowledgeService:
    """Retrieves verified, clinic-isolated knowledge without LLM or hallucination."""

    def __init__(self, repository: ClinicRepository) -> None:
        self._repo = repository
        self._logger = get_logger("app.services.clinic_knowledge")

    def get_full_config(self, clinic_id: str) -> ClinicConfig:
        """Return complete verified configuration for a clinic."""
        return self._repo.get_clinic(clinic_id)

    def get_optional_config(self, clinic_id: str) -> ClinicConfig | None:
        """Return clinic configuration if registered, otherwise None."""
        return self._repo.get_clinic_optional(clinic_id)

    def get_profile(self, clinic_id: str) -> ClinicProfileResponse:
        """Return clinic profile and operating information."""
        cfg = self._repo.get_clinic(clinic_id)
        return ClinicProfileResponse(
            clinic_id=cfg.clinic_id,
            name=cfg.name,
            description=cfg.description,
            clinic_type=cfg.clinic_type,
            address=cfg.address,
            city=cfg.city,
            state=cfg.state,
            country=cfg.country,
            contact_phone=cfg.contact_phone,
            email=cfg.email,
            website=cfg.website,
            operating_hours=cfg.operating_hours,
            weekly_holidays=cfg.weekly_holidays,
            special_holidays=cfg.special_holidays,
            emergency_contact=cfg.emergency_contact,
            personality=cfg.personality,
        )

    def get_services(
        self,
        clinic_id: str,
        *,
        speciality: str | None = None,
        only_offered: bool = True,
    ) -> list[ClinicServiceItem]:
        """Return clinic services, optionally filtered by speciality."""
        cfg = self._repo.get_clinic(clinic_id)
        items = cfg.services
        if only_offered:
            items = [s for s in items if s.is_offered]
        if speciality:
            target = speciality.strip().lower()
            items = [s for s in items if target in s.speciality.lower() or target in s.name.lower()]
        return items

    def get_doctors(
        self,
        clinic_id: str,
        *,
        speciality: str | None = None,
        doctor_name: str | None = None,
    ) -> list[ClinicDoctorItem]:
        """Return doctor profiles for a clinic, filtered by speciality or name."""
        cfg = self._repo.get_clinic(clinic_id)
        items = cfg.doctors
        if speciality:
            target = speciality.strip().lower()
            items = [d for d in items if target in d.speciality.lower() or target in d.name.lower()]
        if doctor_name:
            target_name = doctor_name.strip().lower()
            items = [d for d in items if target_name in d.name.lower()]
        return items

    def query_knowledge(
        self,
        clinic_id: str,
        query: str,
        *,
        intent: ReceptionistIntent | None = None,
    ) -> KnowledgeQueryResult:
        """Deterministically retrieve only the clinic facts relevant to the query."""
        cfg = self._repo.get_clinic(clinic_id)
        resolved_intent = intent or classify_intent(query).intent
        q_lower = query.lower()

        matched_topics: list[str] = []
        facts: dict[str, Any] = {"clinic_name": cfg.name, "clinic_type": cfg.clinic_type}
        missing_fields: list[str] = []

        wants_timings = resolved_intent == ReceptionistIntent.CLINIC_TIMINGS or bool(
            re.search(r"\b(open|close|hour|timing|sunday|monday|tuesday|wednesday|thursday|friday|saturday|holiday|eppo)\b|நேரம்", q_lower)
        )
        wants_location = resolved_intent == ReceptionistIntent.LOCATION_ENQUIRY or bool(
            re.search(r"\b(address|location|where|city|enga|irukku|landmark)\b|முகவரி|எங்கே", q_lower)
        )
        wants_doctors = resolved_intent == ReceptionistIntent.DOCTOR_ENQUIRY or bool(
            re.search(r"\b(doctor|specialist|cardiologist|dermatologist|pediatrician|ent|orthopedic|physician|irukangala)\b|டாக்டர்|மருத்துவர்", q_lower)
        )
        wants_fees = bool(
            re.search(r"\b(fee|fees|cost|charge|price|evlo|consultation)\b|கட்டணம்", q_lower)
        )
        wants_services = bool(
            re.search(r"\b(service|services|specialit|department|treatment|offer|checkup)\b|சேவை", q_lower)
        )
        wants_languages = bool(
            re.search(r"\b(language|tamil|tanglish|english|pesuvangala)\b|மொழி", q_lower)
        )
        wants_contact = bool(
            re.search(r"\b(phone|number|contact|email|website|call|emergency)\b|எண்", q_lower)
        )

        if wants_timings:
            matched_topics.append("operating_hours")
            day_match = next((d for d in _DAY_NAMES if d in q_lower), None)
            if cfg.operating_hours:
                if day_match:
                    day_entries = [h.model_dump() for h in cfg.operating_hours if h.day == day_match]
                    facts["operating_hours"] = day_entries or [h.model_dump() for h in cfg.operating_hours]
                else:
                    facts["operating_hours"] = [h.model_dump() for h in cfg.operating_hours]
                if cfg.weekly_holidays:
                    facts["weekly_holidays"] = cfg.weekly_holidays
                if cfg.special_holidays:
                    facts["special_holidays"] = cfg.special_holidays
            else:
                missing_fields.append("operating_hours")

        if wants_location:
            matched_topics.append("location")
            loc_parts = [p for p in (cfg.address, cfg.city, cfg.state, cfg.country) if p]
            if loc_parts:
                facts["location"] = ", ".join(loc_parts)
            else:
                missing_fields.append("location")

        if wants_doctors or wants_fees:
            matched_topics.append("doctors")
            matching_doctors = [
                d for d in cfg.doctors
                if d.speciality.lower() in q_lower or d.name.lower() in q_lower
            ]
            selected_doctors = matching_doctors or cfg.doctors
            if selected_doctors:
                facts["doctors"] = [d.model_dump() for d in selected_doctors]
            else:
                missing_fields.append("doctors")

        if wants_services or wants_fees:
            matched_topics.append("services")
            offered = [s for s in cfg.services if s.is_offered]
            matching_services = [
                s for s in offered
                if s.speciality.lower() in q_lower or s.name.lower() in q_lower
            ]
            selected_services = matching_services or offered
            if selected_services:
                facts["services"] = [s.model_dump() for s in selected_services]
            else:
                missing_fields.append("services")

        if wants_fees:
            matched_topics.append("consultation_fees")
            has_any_fee = any(d.consultation_fee for d in cfg.doctors) or any(
                s.consultation_fee for s in cfg.services if s.is_offered
            )
            if not has_any_fee:
                missing_fields.append("consultation_fee")

        if wants_languages:
            matched_topics.append("languages")
            facts["supported_languages"] = cfg.personality.supported_languages

        if wants_contact:
            matched_topics.append("contact")
            contact = {
                k: v
                for k, v in {
                    "contact_phone": cfg.contact_phone,
                    "email": cfg.email,
                    "website": cfg.website,
                    "emergency_contact": cfg.emergency_contact,
                }.items()
                if v
            }
            if contact:
                facts["contact"] = contact
            else:
                missing_fields.append("contact")

        if not matched_topics:
            matched_topics.append("clinic_overview")
            if cfg.description:
                facts["description"] = cfg.description
            facts["supported_languages"] = cfg.personality.supported_languages

        has_verified = len(facts) > 2 or bool(cfg.description)

        self._logger.debug(
            "Knowledge query completed (clinic=%s, topics=%s, missing=%s)",
            cfg.clinic_id,
            matched_topics,
            missing_fields,
        )
        return KnowledgeQueryResult(
            clinic_id=cfg.clinic_id,
            query=query,
            matched_topics=matched_topics,
            facts=facts,
            missing_fields=missing_fields,
            has_verified_data=has_verified,
        )

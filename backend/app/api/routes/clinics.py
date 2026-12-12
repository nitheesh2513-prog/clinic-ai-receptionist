"""Clinic profile, knowledge retrieval, and dev configuration API routes."""

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import get_clinic_knowledge_service, get_clinic_repository
from app.auth.tts_guard import verify_tts_access
from app.conversation.memory import validate_identifier
from app.core.config import Settings
from app.api.dependencies import get_app_settings
from app.schemas.clinic import (
    ClinicConfig,
    ClinicDoctorItem,
    ClinicKnowledgeQueryRequest,
    ClinicKnowledgeQueryResponse,
    ClinicProfileResponse,
    ClinicServiceItem,
)
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import ClinicRepository

router = APIRouter(
    prefix="/clinics",
    tags=["Clinics"],
    dependencies=[Depends(verify_tts_access)],
)


@router.get(
    "/{clinic_id}/profile",
    response_model=ClinicProfileResponse,
    summary="Get verified clinic profile and operating information",
)
def get_clinic_profile(
    clinic_id: str,
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
) -> ClinicProfileResponse:
    """Return profile and operating details for a single isolated clinic."""
    return knowledge_service.get_profile(clinic_id)


@router.get(
    "/{clinic_id}/services",
    response_model=list[ClinicServiceItem],
    summary="Get clinic services",
)
def get_clinic_services(
    clinic_id: str,
    speciality: str | None = Query(default=None, max_length=120),
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
) -> list[ClinicServiceItem]:
    """Return offered services for a specific clinic."""
    return knowledge_service.get_services(clinic_id, speciality=speciality)


@router.get(
    "/{clinic_id}/doctors",
    response_model=list[ClinicDoctorItem],
    summary="Get clinic doctor profiles",
)
def get_clinic_doctors(
    clinic_id: str,
    speciality: str | None = Query(default=None, max_length=120),
    doctor_name: str | None = Query(default=None, max_length=120),
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
) -> list[ClinicDoctorItem]:
    """Return doctor profiles for a specific clinic, filtered by speciality or name."""
    return knowledge_service.get_doctors(
        clinic_id, speciality=speciality, doctor_name=doctor_name
    )


@router.get(
    "/{clinic_id}/knowledge",
    response_model=ClinicConfig,
    summary="Get full verified clinic knowledge configuration",
)
def get_clinic_knowledge(
    clinic_id: str,
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
) -> ClinicConfig:
    """Return full structured configuration for a single clinic."""
    return knowledge_service.get_full_config(clinic_id)


@router.post(
    "/{clinic_id}/knowledge/query",
    response_model=ClinicKnowledgeQueryResponse,
    summary="Query verified clinic knowledge deterministically",
)
def query_clinic_knowledge(
    clinic_id: str,
    payload: ClinicKnowledgeQueryRequest,
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
) -> ClinicKnowledgeQueryResponse:
    """Retrieve only relevant verified facts for a clinic-scoped question."""
    result = knowledge_service.query_knowledge(clinic_id, payload.query)
    return ClinicKnowledgeQueryResponse(
        clinic_id=result.clinic_id,
        query=result.query,
        matched_topics=result.matched_topics,
        facts=result.facts,
        missing_fields=result.missing_fields,
        has_verified_data=result.has_verified_data,
    )


@router.put(
    "/{clinic_id}/config",
    response_model=ClinicConfig,
    summary="Create or update a clinic configuration (development/protected)",
)
def upsert_clinic_config(
    clinic_id: str,
    payload: ClinicConfig,
    repository: ClinicRepository = Depends(get_clinic_repository),
    settings: Settings = Depends(get_app_settings),
) -> ClinicConfig:
    """Save a clinic configuration in development/test or with valid TTS_API_TOKEN."""
    valid_path_id = validate_identifier(clinic_id, "clinic_id")
    if payload.clinic_id != valid_path_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Path clinic_id must match payload clinic_id.",
        )
    if settings.ENVIRONMENT not in ("development", "test") and settings.TTS_API_TOKEN is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clinic configuration writes are disabled without authentication.",
        )
    return repository.upsert_clinic(payload)

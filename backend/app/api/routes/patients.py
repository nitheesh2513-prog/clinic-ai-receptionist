"""Clinic-scoped administrative patient management API routes."""

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status

from app.api.dependencies import get_patient_service
from app.auth.tts_guard import verify_tts_access
from app.schemas.patient import (
    PatientAppointmentsResponse,
    PatientCreateRequest,
    PatientRecord,
    PatientRegistrationResponse,
    PatientSearchResult,
    PatientUpdateRequest,
)
from app.services.patient_service import PatientService

router = APIRouter(
    prefix="/clinics",
    tags=["Patients"],
    dependencies=[Depends(verify_tts_access)],
)


def _is_verified(x_patient_verified: str | None) -> bool:
    return (x_patient_verified or "").strip().lower() == "true"


@router.post(
    "/{clinic_id}/patients",
    response_model=PatientRegistrationResponse,
    summary="Register a new patient or return existing clinic match",
)
def register_patient(
    clinic_id: str,
    payload: PatientCreateRequest,
    response: Response,
    patient_service: PatientService = Depends(get_patient_service),
) -> PatientRegistrationResponse:
    """Register a patient in clinic_id without creating duplicate phone profiles."""
    result = patient_service.register_patient(clinic_id, payload)
    response.status_code = (
        status.HTTP_201_CREATED if result.status == "CREATED" else status.HTTP_200_OK
    )
    return result


@router.get(
    "/{clinic_id}/patients",
    response_model=list[PatientSearchResult],
    summary="Search or list patients within a clinic",
)
def search_patients(
    clinic_id: str,
    patient_id: str | None = Query(default=None, max_length=64),
    phone_number: str | None = Query(default=None, max_length=24),
    patient_name: str | None = Query(default=None, max_length=120),
    patient_service: PatientService = Depends(get_patient_service),
) -> list[PatientSearchResult]:
    """Search patients scoped to clinic_id, returning minimal privacy-safe fields."""
    return patient_service.search_patients(
        clinic_id,
        patient_id=patient_id,
        phone_number=phone_number,
        patient_name=patient_name,
    )


@router.get(
    "/{clinic_id}/patients/{patient_id}",
    response_model=PatientRecord,
    summary="Retrieve verified patient profile",
)
def get_patient_profile(
    clinic_id: str,
    patient_id: str,
    x_patient_verified: str | None = Header(default=None, alias="X-Patient-Verified"),
    patient_service: PatientService = Depends(get_patient_service),
) -> PatientRecord:
    """Retrieve patient profile (requires X-Patient-Verified: true)."""
    return patient_service.get_patient_profile(
        clinic_id,
        patient_id,
        verified=_is_verified(x_patient_verified),
    )


@router.patch(
    "/{clinic_id}/patients/{patient_id}",
    response_model=PatientRecord,
    summary="Update permitted patient profile fields",
)
def update_patient_profile(
    clinic_id: str,
    patient_id: str,
    payload: PatientUpdateRequest,
    x_patient_verified: str | None = Header(default=None, alias="X-Patient-Verified"),
    patient_service: PatientService = Depends(get_patient_service),
) -> PatientRecord:
    """Update permitted patient fields (requires X-Patient-Verified: true)."""
    return patient_service.update_patient_profile(
        clinic_id,
        patient_id,
        payload,
        verified=_is_verified(x_patient_verified),
    )


@router.get(
    "/{clinic_id}/patients/{patient_id}/appointments",
    response_model=PatientAppointmentsResponse,
    summary="Retrieve patient upcoming or historical appointments",
)
def get_patient_appointments(
    clinic_id: str,
    patient_id: str,
    category: Literal["upcoming", "history", "all"] = Query(default="all"),
    x_patient_verified: str | None = Header(default=None, alias="X-Patient-Verified"),
    patient_service: PatientService = Depends(get_patient_service),
) -> PatientAppointmentsResponse:
    """Retrieve patient appointments (requires X-Patient-Verified: true)."""
    return patient_service.get_patient_appointments(
        clinic_id,
        patient_id,
        category=category,
        verified=_is_verified(x_patient_verified),
    )

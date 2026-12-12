"""Doctor availability and appointment booking API routes."""

from datetime import date

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import get_availability_service, get_booking_service
from app.auth.tts_guard import verify_tts_access
from app.schemas.appointment import (
    AppointmentCreateRequest,
    AppointmentRecord,
    DoctorAvailabilityResponse,
)
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService

router = APIRouter(
    prefix="/clinics",
    tags=["Appointments"],
    dependencies=[Depends(verify_tts_access)],
)


@router.get(
    "/{clinic_id}/doctors/{doctor_id}/availability",
    response_model=DoctorAvailabilityResponse,
    summary="Check available appointment slots for a doctor on a date",
)
def get_doctor_availability(
    clinic_id: str,
    doctor_id: str,
    requested_date: date = Query(..., alias="date", description="YYYY-MM-DD"),
    availability_service: AvailabilityService = Depends(get_availability_service),
) -> DoctorAvailabilityResponse:
    """Calculate real available slots for a doctor belonging to clinic_id."""
    return availability_service.get_doctor_availability(
        clinic_id, doctor_id, requested_date
    )


@router.post(
    "/{clinic_id}/appointments",
    response_model=AppointmentRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Book an appointment for a clinic",
)
def create_appointment(
    clinic_id: str,
    payload: AppointmentCreateRequest,
    booking_service: BookingService = Depends(get_booking_service),
) -> AppointmentRecord:
    """Validate, recheck slot availability, and create a confirmed appointment."""
    return booking_service.book_appointment(clinic_id, payload)


@router.get(
    "/{clinic_id}/appointments/{appointment_id}",
    response_model=AppointmentRecord,
    summary="Retrieve an appointment by ID within a clinic",
)
def get_appointment(
    clinic_id: str,
    appointment_id: str,
    booking_service: BookingService = Depends(get_booking_service),
) -> AppointmentRecord:
    """Retrieve appointment details strictly scoped to clinic_id."""
    return booking_service.get_appointment(clinic_id, appointment_id)

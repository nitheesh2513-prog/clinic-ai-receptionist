"""Shared FastAPI dependency providers."""

from fastapi import Depends, Request

from app.conversation.manager import ConversationManager
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings
from app.integrations.fish_audio.client import FishAudioTTSClient
from app.integrations.llm.gemini_client import GeminiLLMClient
from app.integrations.stt.sarvam_client import SarvamSTTClient
from app.integrations.telephony.exotel_client import ExotelClient
from app.scheduling.notification_scheduler import NotificationSchedulerService
from app.services.appointment_repository import AppointmentRepository
from app.services.availability_service import AvailabilityService
from app.services.booking_service import BookingService
from app.services.call_session_repository import CallSessionRepository
from app.services.clinic_knowledge_service import ClinicKnowledgeService
from app.services.clinic_repository import ClinicRepository
from app.services.notification_repository import NotificationRepository
from app.services.patient_repository import PatientRepository
from app.services.patient_service import PatientService
from app.services.stt_service import STTService
from app.services.telephony_service import TelephonyService
from app.services.tts_service import TTSService


def get_app_settings(request: Request) -> Settings:
    """Provide application settings from app state for route dependency injection."""
    return request.app.state.settings


def get_tts_service(settings: Settings = Depends(get_app_settings)) -> TTSService:
    """Provide a configured TTSService backed by Fish Audio."""
    provider = FishAudioTTSClient(settings=settings)
    return TTSService(provider=provider, settings=settings)


def get_stt_service(settings: Settings = Depends(get_app_settings)) -> STTService:
    """Provide a configured STTService backed by Sarvam Saaras v4."""
    provider = SarvamSTTClient(settings=settings)
    return STTService(provider=provider, settings=settings)


def get_conversation_store(request: Request) -> InMemoryConversationStore:
    """Provide the application-scoped in-memory conversation store."""
    return request.app.state.conversation_store


def get_clinic_repository(request: Request) -> ClinicRepository:
    """Provide the application-scoped clinic configuration repository."""
    return request.app.state.clinic_repository


def get_clinic_knowledge_service(
    repository: ClinicRepository = Depends(get_clinic_repository),
) -> ClinicKnowledgeService:
    """Provide a ClinicKnowledgeService backed by the clinic repository."""
    return ClinicKnowledgeService(repository=repository)


def get_appointment_repository(request: Request) -> AppointmentRepository:
    """Provide the application-scoped appointment repository."""
    return request.app.state.appointment_repository


def get_patient_repository(request: Request) -> PatientRepository:
    """Provide the application-scoped patient repository."""
    return request.app.state.patient_repository


def get_notification_repository(request: Request) -> NotificationRepository:
    """Provide the application-scoped notification repository."""
    return request.app.state.notification_repository


def get_call_session_repository(request: Request) -> CallSessionRepository:
    """Provide the application-scoped call session repository."""
    return request.app.state.call_session_repository


def get_telephony_service(
    settings: Settings = Depends(get_app_settings),
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    call_repo: CallSessionRepository = Depends(get_call_session_repository),
) -> TelephonyService:
    """Provide a configured TelephonyService backed by ExotelClient."""
    return TelephonyService(
        clinic_repo=clinic_repo,
        call_repo=call_repo,
        telephony_provider=ExotelClient(settings=settings),
        settings=settings,
    )


def get_notification_scheduler(
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    notif_repo: NotificationRepository = Depends(get_notification_repository),
) -> NotificationSchedulerService:
    """Provide a configured NotificationSchedulerService."""
    return NotificationSchedulerService(
        clinic_repo=clinic_repo,
        notification_repo=notif_repo,
    )


def get_availability_service(
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    appointment_repo: AppointmentRepository = Depends(get_appointment_repository),
) -> AvailabilityService:
    """Provide a configured AvailabilityService."""
    return AvailabilityService(
        clinic_repo=clinic_repo,
        appointment_repo=appointment_repo,
    )


def get_booking_service(
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    appointment_repo: AppointmentRepository = Depends(get_appointment_repository),
    availability_service: AvailabilityService = Depends(get_availability_service),
    patient_repo: PatientRepository = Depends(get_patient_repository),
    notification_scheduler: NotificationSchedulerService = Depends(get_notification_scheduler),
) -> BookingService:
    """Provide a configured BookingService."""
    return BookingService(
        clinic_repo=clinic_repo,
        appointment_repo=appointment_repo,
        availability_service=availability_service,
        patient_repo=patient_repo,
        notification_scheduler=notification_scheduler,
    )


def get_patient_service(
    clinic_repo: ClinicRepository = Depends(get_clinic_repository),
    patient_repo: PatientRepository = Depends(get_patient_repository),
    appointment_repo: AppointmentRepository = Depends(get_appointment_repository),
) -> PatientService:
    """Provide a configured PatientService."""
    return PatientService(
        clinic_repo=clinic_repo,
        patient_repo=patient_repo,
        appointment_repo=appointment_repo,
    )


def get_conversation_manager(
    settings: Settings = Depends(get_app_settings),
    store: InMemoryConversationStore = Depends(get_conversation_store),
    knowledge_service: ClinicKnowledgeService = Depends(get_clinic_knowledge_service),
    availability_service: AvailabilityService = Depends(get_availability_service),
    booking_service: BookingService = Depends(get_booking_service),
    patient_service: PatientService = Depends(get_patient_service),
) -> ConversationManager:
    """Provide a configured ConversationManager backed by the selected LLM provider."""
    llm_provider = GeminiLLMClient(settings=settings)
    return ConversationManager(
        llm_provider=llm_provider,
        store=store,
        settings=settings,
        knowledge_service=knowledge_service,
        availability_service=availability_service,
        booking_service=booking_service,
        patient_service=patient_service,
    )

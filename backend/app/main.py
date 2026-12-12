"""FastAPI application factory and lifecycle management."""

import time
import uuid
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.appointments import router as appointments_router
from app.api.routes.clinics import router as clinics_router
from app.api.routes.conversation import router as conversation_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.health import router as health_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.patients import router as patients_router
from app.api.routes.telephony import router as telephony_router
from app.api.routes.voice import router as voice_router
from app.auth.tts_guard import SlidingWindowRateLimiter
from app.conversation.memory import InMemoryConversationStore
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging, get_logger
from app.jobs.notification_worker import NotificationWorker
from app.notifications.providers import (
    MockNotificationProvider,
    NotificationDispatcher,
    UnconfiguredChannelProvider,
)
from app.services.appointment_repository import InMemoryAppointmentRepository
from app.services.call_session_repository import (
    InMemoryCallSessionRepository,
    PostgresCallSessionRepository,
)
from app.services.clinic_repository import InMemoryClinicRepository
from app.services.notification_repository import (
    InMemoryNotificationRepository,
    PostgresNotificationRepository,
)
from app.services.patient_repository import InMemoryPatientRepository


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and graceful shutdown."""
    settings: Settings = app.state.settings
    logger = get_logger("app.lifecycle")
    logger.info(
        "Starting %s v%s (env=%s, tz=%s)",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.ENVIRONMENT,
        settings.BUSINESS_TIMEZONE,
    )
    worker: NotificationWorker | None = getattr(app.state, "notification_worker", None)
    if worker is not None and settings.ENVIRONMENT != "test" and settings.ENABLE_IN_PROCESS_WORKER:
        worker.start()
    yield
    if worker is not None:
        await worker.stop()
    logger.info("Shutting down %s gracefully", settings.APP_NAME)


def create_application(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    if settings is None:
        resolved_settings.validate_production_settings()
    configure_logging(resolved_settings)

    application = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        debug=resolved_settings.DEBUG,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.tts_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.TTS_RATE_LIMIT_REQUESTS,
        window_seconds=resolved_settings.TTS_RATE_LIMIT_WINDOW_SECONDS,
    )
    application.state.conversation_store = InMemoryConversationStore(
        max_history_messages=resolved_settings.CONVERSATION_MAX_HISTORY_MESSAGES,
    )
    application.state.clinic_repository = InMemoryClinicRepository()
    application.state.appointment_repository = InMemoryAppointmentRepository()
    application.state.patient_repository = InMemoryPatientRepository()

    if (
        resolved_settings.ENVIRONMENT != "test"
        and resolved_settings.DATABASE_URL
        and resolved_settings.DATABASE_URL.get_secret_value().strip()
    ):
        dsn = resolved_settings.DATABASE_URL.get_secret_value().strip()
        notif_repo = PostgresNotificationRepository(dsn)
        call_repo = PostgresCallSessionRepository(dsn)
    else:
        notif_repo = InMemoryNotificationRepository()
        call_repo = InMemoryCallSessionRepository()

    application.state.call_session_repository = call_repo

    dispatcher = NotificationDispatcher(
        providers={
            "mock": MockNotificationProvider(),
            "sms": UnconfiguredChannelProvider("sms"),
            "whatsapp": UnconfiguredChannelProvider("whatsapp"),
        }
    )
    application.state.notification_repository = notif_repo
    application.state.notification_dispatcher = dispatcher
    application.state.notification_worker = NotificationWorker(
        notification_repo=notif_repo,
        dispatcher=dispatcher,
        poll_interval_seconds=resolved_settings.NOTIFICATION_WORKER_POLL_SECONDS,
    )

    @application.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def request_context_middleware(request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        start = time.perf_counter()
        logger = get_logger("app.http")
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - start) * 1000
            logger.exception(
                "Unhandled error: %s %s (%.2fms)",
                request.method,
                request.url.path,
                duration_ms,
                extra={"request_id": request_id},
            )
            raise
        duration_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), geolocation=()"
        logger.info(
            "%s %s -> %d (%.2fms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
            extra={"request_id": request_id},
        )
        return response

    # Root health endpoint for infrastructure/Docker probes
    application.include_router(health_router)
    # Versioned API routes
    application.include_router(health_router, prefix="/api/v1")
    application.include_router(voice_router, prefix="/api/v1")
    application.include_router(conversation_router, prefix="/api/v1")
    application.include_router(clinics_router, prefix="/api/v1")
    application.include_router(appointments_router, prefix="/api/v1")
    application.include_router(patients_router, prefix="/api/v1")
    application.include_router(notifications_router, prefix="/api/v1")
    application.include_router(telephony_router, prefix="/api/v1")
    application.include_router(dashboard_router, prefix="/api/v1")

    return application


app = create_application()

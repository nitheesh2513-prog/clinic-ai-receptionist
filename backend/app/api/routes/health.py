"""Health-check and dependency readiness API routes."""

from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["Health"])


def check_database_connection(dsn: str) -> None:
    """Execute a lightweight SELECT 1 against PostgreSQL."""
    with psycopg.connect(dsn, connect_timeout=3) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check(settings: Settings = Depends(get_app_settings)) -> HealthResponse:
    """Return current service health, version, environment, and timezone-aware timestamp."""
    now = datetime.now(tz=ZoneInfo(settings.BUSINESS_TIMEZONE))
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timezone=settings.BUSINESS_TIMEZONE,
        timestamp=now,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness check",
)
def readiness_check(settings: Settings = Depends(get_app_settings)) -> ReadinessResponse | JSONResponse:
    """Verify PostgreSQL connectivity when DATABASE_URL is configured."""
    now = datetime.now(tz=ZoneInfo(settings.BUSINESS_TIMEZONE))
    dsn = settings.DATABASE_URL.get_secret_value().strip() if settings.DATABASE_URL else ""
    if not dsn or settings.ENVIRONMENT == "test":
        db_status = "in_memory" if not dsn else "skipped_in_test"
        return ReadinessResponse(
            status="ready",
            database=db_status,
            environment=settings.ENVIRONMENT,
            timestamp=now,
        )

    try:
        check_database_connection(dsn)
    except Exception:
        payload = ReadinessResponse(
            status="not_ready",
            database="unavailable",
            environment=settings.ENVIRONMENT,
            timestamp=now,
        )
        return JSONResponse(status_code=503, content=payload.model_dump(mode="json"))

    return ReadinessResponse(
        status="ready",
        database="connected",
        environment=settings.ENVIRONMENT,
        timestamp=now,
    )

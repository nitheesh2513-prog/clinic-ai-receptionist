"""Phase 10 integration tests for production readiness, security headers, and config validation."""

from pydantic import SecretStr
import pytest
from fastapi.testclient import TestClient

from app.api.routes import health as health_routes
from app.core.config import Settings
from app.main import create_application


def test_health_and_security_headers() -> None:
    """Health endpoint returns 200 and security headers are applied to responses."""
    settings = Settings(ENVIRONMENT="test")
    app = create_application(settings)
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert resp.headers["Permissions-Policy"] == "camera=(), geolocation=()"


def test_readiness_endpoint_db_connected_and_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Readiness endpoint checks PostgreSQL connectivity in non-test environments."""
    settings = Settings(
        ENVIRONMENT="staging",
        DATABASE_URL=SecretStr("postgresql://postgres:pass@localhost:5432/postgres"),
        ENABLE_IN_PROCESS_WORKER=False,
    )
    app = create_application(settings)

    monkeypatch.setattr(health_routes, "check_database_connection", lambda _dsn: None)
    with TestClient(app) as client:
        ok_resp = client.get("/api/v1/health/ready")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["status"] == "ready"
        assert ok_resp.json()["database"] == "connected"

    def _fail(_dsn: str) -> None:
        raise RuntimeError("connection refused")

    monkeypatch.setattr(health_routes, "check_database_connection", _fail)
    with TestClient(app) as client:
        fail_resp = client.get("/api/v1/health/ready")
        assert fail_resp.status_code == 503
        assert fail_resp.json()["status"] == "not_ready"
        assert fail_resp.json()["database"] == "unavailable"


def test_production_settings_validation() -> None:
    """Production mode fails fast when required secrets or non-localhost CORS are missing."""
    insecure = Settings(_env_file=None, ENVIRONMENT="production")
    with pytest.raises(ValueError, match="AUTH_SECRET_KEY"):
        insecure.validate_production_settings()

    valid = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        AUTH_SECRET_KEY=SecretStr("a" * 64),
        DATABASE_URL=SecretStr("postgresql://postgres:pass@db.example.com:5432/postgres"),
        CORS_ORIGINS=["https://app.exampleclinic.com"],
        DEBUG=False,
    )
    valid.validate_production_settings()


def test_in_process_worker_can_be_disabled() -> None:
    """Setting ENABLE_IN_PROCESS_WORKER=False prevents FastAPI lifespan from starting the worker."""
    settings = Settings(ENVIRONMENT="development", ENABLE_IN_PROCESS_WORKER=False)
    app = create_application(settings)
    with TestClient(app):
        worker = app.state.notification_worker
        assert worker._task is None

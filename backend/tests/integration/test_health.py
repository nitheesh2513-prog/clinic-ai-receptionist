"""Integration tests for FastAPI health-check endpoints."""

from datetime import datetime

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_application


def _make_test_client() -> TestClient:
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)
    return TestClient(app)


def test_root_health_check() -> None:
    """Verify GET /health returns valid status and Asia/Kolkata timestamp."""
    with _make_test_client() as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert "X-Request-ID" in response.headers

    data = response.json()
    assert data["status"] == "ok"
    assert data["service"] == "Clinic AI Receptionist"
    assert data["version"] == "0.1.0"
    assert data["environment"] == "test"
    assert data["timezone"] == "Asia/Kolkata"

    parsed_ts = datetime.fromisoformat(data["timestamp"])
    assert parsed_ts.utcoffset() is not None


def test_versioned_health_check_preserves_request_id() -> None:
    """Verify GET /api/v1/health preserves client-supplied X-Request-ID."""
    with _make_test_client() as client:
        response = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc-123"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-abc-123"
    assert response.json()["status"] == "ok"

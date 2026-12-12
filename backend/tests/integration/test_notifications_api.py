"""Integration tests for booking-triggered notifications and notification APIs."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_application
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem, OperatingHoursEntry


def _next_monday() -> date:
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _setup_app() -> TestClient:
    settings = Settings(_env_file=None, ENVIRONMENT="test")
    app = create_application(settings=settings)
    return TestClient(app)


def test_booking_creates_notifications_and_api_isolates_clinics() -> None:
    """Verify Phase 5 booking schedules notifications and API enforces clinic isolation."""
    monday_iso = _next_monday().isoformat()
    with _setup_app() as client:
        client.put(
            "/api/v1/clinics/clinic-a/config",
            json=ClinicConfig(
                clinic_id="clinic-a",
                name="Alpha Clinic",
                operating_hours=[
                    OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="13:00")
                ],
                doctors=[
                    ClinicDoctorItem(
                        doctor_id="doc-1",
                        name="Dr. Kumar",
                        speciality="General",
                        working_days=["monday"],
                        working_hours_start="09:00",
                        working_hours_end="12:00",
                        appointment_duration_minutes=30,
                    )
                ],
            ).model_dump(),
        )
        client.put(
            "/api/v1/clinics/clinic-b/config",
            json=ClinicConfig(clinic_id="clinic-b", name="Beta Clinic").model_dump(),
        )

        # Configure clinic-a settings
        s_resp = client.patch(
            "/api/v1/clinics/clinic-a/notification-settings",
            json={"template_language": "ta-en", "max_retries": 2},
        )
        assert s_resp.status_code == 200
        assert s_resp.json()["template_language"] == "ta-en"
        assert client.get("/api/v1/clinics/clinic-b/notification-settings").json()["max_retries"] == 3

        # Book appointment -> triggers NotificationSchedulerService
        book_resp = client.post(
            "/api/v1/clinics/clinic-a/appointments",
            json={
                "doctor_id": "doc-1",
                "patient_name": "Arun",
                "patient_phone": "+919876543210",
                "appointment_date": monday_iso,
                "start_time": "09:00",
            },
        )
        assert book_resp.status_code == 201
        appt_id = book_resp.json()["appointment_id"]

        notifs = client.get(f"/api/v1/clinics/clinic-a/notifications?appointment_id={appt_id}")
        assert notifs.status_code == 200
        items = notifs.json()
        assert len(items) >= 1
        assert items[0]["status"] == "PENDING"
        assert "Vanakkam" in items[0]["message"]

        nid = items[0]["notification_id"]
        assert client.get(f"/api/v1/clinics/clinic-a/notifications/{nid}").status_code == 200
        # Cross-clinic isolation
        assert client.get(f"/api/v1/clinics/clinic-b/notifications/{nid}").status_code == 404
        assert client.get("/api/v1/clinics/clinic-b/notifications").json() == []

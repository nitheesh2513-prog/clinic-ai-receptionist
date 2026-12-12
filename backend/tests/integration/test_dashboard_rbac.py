"""Integration tests for Phase 9 Dashboard APIs, RBAC, and tenant isolation."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.auth.rbac import AuthenticatedUser, create_signed_token
from app.core.config import Settings
from app.main import create_application
from app.schemas.clinic import ClinicConfig, ClinicDoctorItem, OperatingHoursEntry
from app.schemas.patient import PatientCreateRequest


def _next_monday() -> date:
    today = date.today()
    days_ahead = (0 - today.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return today + timedelta(days=days_ahead)


def _setup_client() -> tuple[TestClient, str]:
    auth_secret = "test-auth-signing-secret-32-bytes"
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="test",
        AUTH_SECRET_KEY=auth_secret,
        EXOTEL_ACCOUNT_SID="ns6b11",
        EXOTEL_API_KEY="super-secret-exotel-key",
        EXOTEL_API_TOKEN="super-secret-exotel-token",
        EXOTEL_WEBHOOK_SECRET="super-secret-webhook",
    )
    app = create_application(settings=settings)
    app.state.clinic_repository.upsert_clinic(
        ClinicConfig(
            clinic_id="clinic-a",
            name="Alpha Clinic",
            operating_hours=[
                OperatingHoursEntry(day="monday", is_open=True, open_time="09:00", close_time="17:00")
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
        )
    )
    app.state.clinic_repository.upsert_clinic(
        ClinicConfig(clinic_id="clinic-b", name="Beta Clinic")
    )
    return TestClient(app), auth_secret


def test_dashboard_overview_appointments_cancel_and_masked_telephony() -> None:
    """Verify dashboard metrics, paginated filters, cancel->notification cancel, and no secret leaks."""
    client, secret = _setup_client()
    token_a = create_signed_token(
        AuthenticatedUser(user_id="staff-a", role="receptionist", clinic_ids=("clinic-a",)),
        secret,
    )
    headers_a = {"Authorization": f"Bearer {token_a}"}
    monday_iso = _next_monday().isoformat()

    with client:
        # /auth/me
        me = client.get("/api/v1/auth/me", headers=headers_a)
        assert me.status_code == 200
        assert me.json()["role"] == "receptionist"

        # Register a patient & book an appointment
        p_resp = client.post(
            "/api/v1/clinics/clinic-a/patients",
            json={"patient_name": "Arun", "phone_number": "9876543210"},
            headers=headers_a,
        )
        assert p_resp.status_code == 201

        b_resp = client.post(
            "/api/v1/clinics/clinic-a/appointments",
            json={
                "doctor_id": "doc-1",
                "patient_name": "Arun",
                "patient_phone": "+919876543210",
                "appointment_date": monday_iso,
                "start_time": "09:00",
            },
            headers=headers_a,
        )
        assert b_resp.status_code == 201
        appt_id = b_resp.json()["appointment_id"]

        # Overview reflects real data
        ov = client.get("/api/v1/clinics/clinic-a/dashboard/overview", headers=headers_a)
        assert ov.status_code == 200
        ov_data = ov.json()
        assert ov_data["total_patients"] == 1
        assert ov_data["upcoming_appointments"] == 1
        assert ov_data["pending_notifications"] >= 1
        assert len(ov_data["activity_series"]) == 7

        # Paginated appointment search
        appts = client.get(
            "/api/v1/clinics/clinic-a/appointments?search=Arun&limit=10&offset=0",
            headers=headers_a,
        )
        assert appts.status_code == 200
        assert appts.json()["total"] == 1

        # Cancel appointment -> cancels pending notifications
        cancel = client.patch(
            f"/api/v1/clinics/clinic-a/appointments/{appt_id}/status",
            json={"status": "CANCELLED"},
            headers=headers_a,
        )
        assert cancel.status_code == 200
        assert cancel.json()["appointment_status"] == "CANCELLED"
        notifs = client.get("/api/v1/clinics/clinic-a/notifications", headers=headers_a).json()
        assert all(n["status"] == "CANCELLED" for n in notifs)

        # Telephony status is masked and never leaks secrets
        tel = client.get("/api/v1/clinics/clinic-a/telephony/status", headers=headers_a)
        assert tel.status_code == 200
        raw_text = tel.text
        assert "super-secret-exotel-key" not in raw_text
        assert "super-secret-exotel-token" not in raw_text
        assert "super-secret-webhook" not in raw_text
        assert tel.json()["masked_account_sid"] == "ns***11"


def test_rbac_and_cross_clinic_tenant_isolation() -> None:
    """Verify unauthenticated requests are 401 and Clinic A token gets 403 on Clinic B."""
    client, secret = _setup_client()
    token_a = create_signed_token(
        AuthenticatedUser(user_id="staff-a", role="admin", clinic_ids=("clinic-a",)),
        secret,
    )
    expired = create_signed_token(
        AuthenticatedUser(user_id="staff-a", role="admin", clinic_ids=("clinic-a",)),
        secret,
        expires_in_seconds=-10,
    )

    with client:
        # Unauthenticated rejected
        assert client.get("/api/v1/clinics/clinic-a/dashboard/overview").status_code == 401
        assert (
            client.get(
                "/api/v1/clinics/clinic-a/dashboard/overview",
                headers={"Authorization": f"Bearer {expired}"},
            ).status_code
            == 401
        )

        # Clinic A token cannot access Clinic B endpoints
        headers_a = {"Authorization": f"Bearer {token_a}"}
        assert (
            client.get("/api/v1/clinics/clinic-b/dashboard/overview", headers=headers_a).status_code
            == 403
        )
        assert (
            client.get("/api/v1/clinics/clinic-b/appointments", headers=headers_a).status_code
            == 403
        )
        assert (
            client.get("/api/v1/clinics/clinic-b/patients", headers=headers_a).status_code
            == 403
        )
        assert (
            client.get("/api/v1/clinics/clinic-b/calls", headers=headers_a).status_code
            == 403
        )

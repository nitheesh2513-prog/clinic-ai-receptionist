import type { AppointmentRecord } from "../types/appointment";
import type {
  AuthMeResponse,
  DashboardOverviewResponse,
  PaginatedAppointmentsResponse,
  TelephonyStatusResponse,
} from "../types/dashboard";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

function buildHeaders(token?: string): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (token && token.trim()) {
    const trimmed = token.trim();
    if (trimmed.includes(".")) {
      headers["Authorization"] = `Bearer ${trimmed}`;
    } else {
      headers["X-API-Key"] = trimmed;
    }
  }
  return headers;
}

export async function fetchAuthMe(token?: string): Promise<AuthMeResponse> {
  const res = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
    headers: buildHeaders(token),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Authentication failed (${res.status})`);
  }
  return (await res.json()) as AuthMeResponse;
}

export async function fetchDashboardOverview(
  clinicId: string,
  token?: string
): Promise<DashboardOverviewResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/dashboard/overview`,
    { headers: buildHeaders(token) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load dashboard (${res.status})`);
  }
  return (await res.json()) as DashboardOverviewResponse;
}

export async function fetchClinicAppointments(
  clinicId: string,
  params: {
    doctor_id?: string;
    date?: string;
    status?: string;
    search?: string;
    limit?: number;
    offset?: number;
  },
  token?: string
): Promise<PaginatedAppointmentsResponse> {
  const qs = new URLSearchParams();
  if (params.doctor_id) qs.set("doctor_id", params.doctor_id);
  if (params.date) qs.set("date", params.date);
  if (params.status) qs.set("status", params.status);
  if (params.search) qs.set("search", params.search);
  qs.set("limit", String(params.limit ?? 20));
  qs.set("offset", String(params.offset ?? 0));

  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/appointments?${qs.toString()}`,
    { headers: buildHeaders(token) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load appointments (${res.status})`);
  }
  return (await res.json()) as PaginatedAppointmentsResponse;
}

export async function updateAppointmentStatus(
  clinicId: string,
  appointmentId: string,
  status: "CONFIRMED" | "CANCELLED",
  token?: string
): Promise<AppointmentRecord> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/appointments/${encodeURIComponent(appointmentId)}/status`,
    {
      method: "PATCH",
      headers: buildHeaders(token),
      body: JSON.stringify({ status }),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Status update failed (${res.status})`);
  }
  return (await res.json()) as AppointmentRecord;
}

export async function fetchTelephonyStatus(
  clinicId: string,
  token?: string
): Promise<TelephonyStatusResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/telephony/status`,
    { headers: buildHeaders(token) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load telephony status (${res.status})`);
  }
  return (await res.json()) as TelephonyStatusResponse;
}

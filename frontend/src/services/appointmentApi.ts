import type {
  AppointmentCreateRequest,
  AppointmentRecord,
  DoctorAvailabilityResponse,
} from "../types/appointment";
import type { ClinicDoctorItem } from "../types/clinic";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

function buildHeaders(apiToken?: string): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (apiToken && apiToken.trim()) {
    headers["X-API-Key"] = apiToken.trim();
  }
  return headers;
}

export async function fetchClinicDoctors(
  clinicId: string,
  speciality?: string,
  apiToken?: string
): Promise<ClinicDoctorItem[]> {
  const params = new URLSearchParams();
  if (speciality && speciality.trim()) {
    params.set("speciality", speciality.trim());
  }
  const qs = params.toString() ? `?${params.toString()}` : "";
  const response = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/doctors${qs}`,
    { headers: buildHeaders(apiToken) }
  );
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load doctors (${response.status})`);
  }
  return (await response.json()) as ClinicDoctorItem[];
}

export async function fetchDoctorAvailability(
  clinicId: string,
  doctorId: string,
  date: string,
  apiToken?: string
): Promise<DoctorAvailabilityResponse> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/doctors/${encodeURIComponent(doctorId)}/availability?date=${encodeURIComponent(date)}`,
    { headers: buildHeaders(apiToken) }
  );
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load availability (${response.status})`);
  }
  return (await response.json()) as DoctorAvailabilityResponse;
}

export async function createAppointment(
  clinicId: string,
  payload: AppointmentCreateRequest,
  apiToken?: string
): Promise<AppointmentRecord> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/appointments`,
    {
      method: "POST",
      headers: buildHeaders(apiToken),
      body: JSON.stringify(payload),
    }
  );
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to book appointment (${response.status})`);
  }
  return (await response.json()) as AppointmentRecord;
}

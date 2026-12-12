import type {
  PatientAppointmentsResponse,
  PatientCreateRequest,
  PatientRecord,
  PatientRegistrationResponse,
  PatientSearchResult,
  PatientUpdateRequest,
} from "../types/patient";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

function buildHeaders(apiToken?: string, verified = false): HeadersInit {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (apiToken && apiToken.trim()) {
    headers["X-API-Key"] = apiToken.trim();
  }
  if (verified) {
    headers["X-Patient-Verified"] = "true";
  }
  return headers;
}

export async function registerPatient(
  clinicId: string,
  payload: PatientCreateRequest,
  apiToken?: string
): Promise<PatientRegistrationResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/patients`,
    {
      method: "POST",
      headers: buildHeaders(apiToken),
      body: JSON.stringify(payload),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Registration failed (${res.status})`);
  }
  return (await res.json()) as PatientRegistrationResponse;
}

export async function searchPatients(
  clinicId: string,
  query: { patient_id?: string; phone_number?: string; patient_name?: string },
  apiToken?: string
): Promise<PatientSearchResult[]> {
  const params = new URLSearchParams();
  if (query.patient_id?.trim()) params.set("patient_id", query.patient_id.trim());
  if (query.phone_number?.trim()) params.set("phone_number", query.phone_number.trim());
  if (query.patient_name?.trim()) params.set("patient_name", query.patient_name.trim());
  const qs = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/patients${qs}`,
    { headers: buildHeaders(apiToken) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Search failed (${res.status})`);
  }
  return (await res.json()) as PatientSearchResult[];
}

export async function fetchPatientProfile(
  clinicId: string,
  patientId: string,
  apiToken?: string,
  verified = true
): Promise<PatientRecord> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/patients/${encodeURIComponent(patientId)}`,
    { headers: buildHeaders(apiToken, verified) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Profile fetch failed (${res.status})`);
  }
  return (await res.json()) as PatientRecord;
}

export async function updatePatientProfile(
  clinicId: string,
  patientId: string,
  payload: PatientUpdateRequest,
  apiToken?: string,
  verified = true
): Promise<PatientRecord> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/patients/${encodeURIComponent(patientId)}`,
    {
      method: "PATCH",
      headers: buildHeaders(apiToken, verified),
      body: JSON.stringify(payload),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Update failed (${res.status})`);
  }
  return (await res.json()) as PatientRecord;
}

export async function fetchPatientAppointments(
  clinicId: string,
  patientId: string,
  category: "upcoming" | "history" | "all",
  apiToken?: string,
  verified = true
): Promise<PatientAppointmentsResponse> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/patients/${encodeURIComponent(patientId)}/appointments?category=${category}`,
    { headers: buildHeaders(apiToken, verified) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Appointments fetch failed (${res.status})`);
  }
  return (await res.json()) as PatientAppointmentsResponse;
}

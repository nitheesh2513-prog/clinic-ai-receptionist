import type { ClinicConfig } from "../types/clinic";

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

export async function fetchClinicConfig(
  clinicId: string,
  apiToken?: string
): Promise<ClinicConfig> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/knowledge`,
    { headers: buildHeaders(apiToken) }
  );
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load clinic (${response.status})`);
  }
  return (await response.json()) as ClinicConfig;
}

export async function saveClinicConfig(
  config: ClinicConfig,
  apiToken?: string
): Promise<ClinicConfig> {
  const response = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(config.clinic_id)}/config`,
    {
      method: "PUT",
      headers: buildHeaders(apiToken),
      body: JSON.stringify(config),
    }
  );
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to save clinic (${response.status})`);
  }
  return (await response.json()) as ClinicConfig;
}

import type { CallHistoryItem } from "../types/telephony";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

function buildHeaders(apiToken?: string, json = false): HeadersInit {
  const headers: Record<string, string> = {};
  if (json) {
    headers["Content-Type"] = "application/json";
  }
  if (apiToken && apiToken.trim()) {
    const trimmed = apiToken.trim();
    if (trimmed.includes(".")) {
      headers["Authorization"] = `Bearer ${trimmed}`;
    } else {
      headers["X-API-Key"] = trimmed;
    }
  }
  return headers;
}

export async function fetchClinicCalls(
  clinicId: string,
  apiToken?: string
): Promise<CallHistoryItem[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/calls`,
    { headers: buildHeaders(apiToken) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load calls (${res.status})`);
  }
  return (await res.json()) as CallHistoryItem[];
}

export interface TelephonySettingsPayload {
  exotel_phone_number: string;
  staff_transfer_number?: string | null;
  inbound_enabled: boolean;
  outbound_enabled: boolean;
}

export async function saveTelephonySettings(
  clinicId: string,
  payload: TelephonySettingsPayload,
  apiToken?: string
): Promise<void> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/telephony/settings`,
    {
      method: "PUT",
      headers: buildHeaders(apiToken, true),
      body: JSON.stringify(payload),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to save telephony settings (${res.status})`);
  }
}

export interface OutboundCallPayload {
  clinic_id: string;
  to_number: string;
  purpose: "confirmation" | "reminder" | "callback" | "followup";
  consent_verified: boolean;
  dnd_checked: boolean;
}

export async function triggerOutboundCall(
  payload: OutboundCallPayload,
  apiToken?: string
): Promise<{ call_id: string; exotel_call_sid: string; call_status: string }> {
  const res = await fetch(`${API_BASE_URL}/api/v1/telephony/exotel/outbound`, {
    method: "POST",
    headers: buildHeaders(apiToken, true),
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Outbound call failed (${res.status})`);
  }
  return (await res.json()) as {
    call_id: string;
    exotel_call_sid: string;
    call_status: string;
  };
}

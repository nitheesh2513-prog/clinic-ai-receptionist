import type {
  ClinicNotificationSettings,
  NotificationRecord,
} from "../types/notification";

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

export async function fetchClinicNotifications(
  clinicId: string,
  apiToken?: string
): Promise<NotificationRecord[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/notifications`,
    { headers: buildHeaders(apiToken) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load notifications (${res.status})`);
  }
  return (await res.json()) as NotificationRecord[];
}

export async function retryClinicNotification(
  clinicId: string,
  notificationId: string,
  apiToken?: string
): Promise<NotificationRecord> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/notifications/${encodeURIComponent(notificationId)}/retry`,
    {
      method: "POST",
      headers: buildHeaders(apiToken),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Retry failed (${res.status})`);
  }
  return (await res.json()) as NotificationRecord;
}

export async function fetchNotificationSettings(
  clinicId: string,
  apiToken?: string
): Promise<ClinicNotificationSettings> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/notification-settings`,
    { headers: buildHeaders(apiToken) }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to load settings (${res.status})`);
  }
  return (await res.json()) as ClinicNotificationSettings;
}

export async function updateNotificationSettings(
  clinicId: string,
  patch: Partial<ClinicNotificationSettings>,
  apiToken?: string
): Promise<ClinicNotificationSettings> {
  const res = await fetch(
    `${API_BASE_URL}/api/v1/clinics/${encodeURIComponent(clinicId)}/notification-settings`,
    {
      method: "PATCH",
      headers: buildHeaders(apiToken),
      body: JSON.stringify(patch),
    }
  );
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail ?? `Failed to save settings (${res.status})`);
  }
  return (await res.json()) as ClinicNotificationSettings;
}

import { useEffect, useState } from "react";
import {
  fetchClinicNotifications,
  fetchNotificationSettings,
  retryClinicNotification,
  updateNotificationSettings,
} from "../services/notificationApi";
import type {
  ClinicNotificationSettings,
  NotificationRecord,
} from "../types/notification";

interface PanelProps {
  clinicId?: string;
  apiToken?: string;
}

export function NotificationsPanel(props: PanelProps = {}) {
  const [clinicId, setClinicId] = useState(props.clinicId ?? "clinic-01");
  const [apiToken, setApiToken] = useState(props.apiToken ?? "");

  useEffect(() => {
    if (props.clinicId !== undefined) setClinicId(props.clinicId);
  }, [props.clinicId]);

  useEffect(() => {
    if (props.apiToken !== undefined) setApiToken(props.apiToken);
  }, [props.apiToken]);
  const [settings, setSettings] = useState<ClinicNotificationSettings | null>(null);
  const [items, setItems] = useState<NotificationRecord[]>([]);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleLoad = async () => {
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const [cfg, list] = await Promise.all([
        fetchNotificationSettings(clinicId.trim(), apiToken),
        fetchClinicNotifications(clinicId.trim(), apiToken),
      ]);
      setSettings(cfg);
      setItems(list);
      setInfoMessage(`Loaded ${list.length} notification(s).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load notifications.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveSettings = async () => {
    if (!settings) return;
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const updated = await updateNotificationSettings(
        clinicId.trim(),
        {
          confirmations_enabled: settings.confirmations_enabled,
          reminder_24h_enabled: settings.reminder_24h_enabled,
          reminder_2h_enabled: settings.reminder_2h_enabled,
          channel: settings.channel,
          template_language: settings.template_language,
        },
        apiToken
      );
      setSettings(updated);
      setInfoMessage("Notification settings saved.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to update settings.");
    } finally {
      setBusy(false);
    }
  };

  const handleRetry = async (notificationId: string) => {
    setErrorMessage(null);
    setBusy(true);
    try {
      const updated = await retryClinicNotification(clinicId.trim(), notificationId, apiToken);
      setItems((prev) =>
        prev.map((item) => (item.notification_id === notificationId ? updated : item))
      );
      setInfoMessage(`Requeued ${notificationId} for retry.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Retry failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-5 space-y-5 text-sm">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Clinic ID</span>
          <input
            value={clinicId}
            onChange={(e) => setClinicId(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Dev API Token</span>
          <input
            type="password"
            value={apiToken}
            onChange={(e) => setApiToken(e.target.value)}
            placeholder="X-API-Key"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
          />
        </label>
        <div className="flex items-end">
          <button
            type="button"
            onClick={handleLoad}
            disabled={busy}
            className="w-full rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Load Settings & History
          </button>
        </div>
      </div>

      {settings && (
        <div className="rounded-lg border border-slate-200 p-3 space-y-3 text-xs">
          <h2 className="font-semibold uppercase tracking-wide text-slate-500">
            Clinic Reminder Settings ({settings.timezone})
          </h2>
          <div className="flex flex-wrap gap-4">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={settings.confirmations_enabled}
                onChange={(e) =>
                  setSettings({ ...settings, confirmations_enabled: e.target.checked })
                }
              />
              Confirmations
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={settings.reminder_24h_enabled}
                onChange={(e) =>
                  setSettings({ ...settings, reminder_24h_enabled: e.target.checked })
                }
              />
              24h Reminder
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={settings.reminder_2h_enabled}
                onChange={(e) =>
                  setSettings({ ...settings, reminder_2h_enabled: e.target.checked })
                }
              />
              2h Reminder
            </label>
          </div>
          <div className="flex flex-wrap gap-3">
            <select
              value={settings.channel}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  channel: e.target.value as ClinicNotificationSettings["channel"],
                })
              }
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              <option value="mock">mock (dev)</option>
              <option value="sms">sms (unconfigured)</option>
              <option value="whatsapp">whatsapp (unconfigured)</option>
            </select>
            <select
              value={settings.template_language}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  template_language: e.target.value as ClinicNotificationSettings["template_language"],
                })
              }
              className="rounded-md border border-slate-300 px-2 py-1"
            >
              <option value="en">English templates</option>
              <option value="ta-en">Tanglish templates</option>
              <option value="ta">Tamil templates</option>
            </select>
            <button
              type="button"
              onClick={handleSaveSettings}
              disabled={busy}
              className="rounded-md border border-slate-300 bg-white px-3 py-1 font-medium text-slate-700 hover:bg-slate-50"
            >
              Save Settings
            </button>
          </div>
        </div>
      )}

      {items.length > 0 && (
        <div className="rounded-lg border border-slate-200 p-3 space-y-2 text-xs">
          <h2 className="font-semibold uppercase tracking-wide text-slate-500">
            Notification History ({items.length})
          </h2>
          <ul className="divide-y divide-slate-200">
            {items.map((n) => (
              <li key={n.notification_id} className="py-2 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-800">
                    {n.notification_type} ({n.channel})
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono">
                    {n.status} (retries: {n.retry_count})
                  </span>
                </div>
                <p className="text-slate-500 font-mono">
                  Scheduled: {n.scheduled_at} | Appt: {n.appointment_id}
                </p>
                {n.last_error && (
                  <p className="text-rose-700">Error: {n.last_error}</p>
                )}
                {n.status === "FAILED" && (
                  <button
                    type="button"
                    onClick={() => handleRetry(n.notification_id)}
                    className="rounded border border-slate-300 px-2 py-0.5 text-slate-700 hover:bg-slate-50"
                  >
                    Retry
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {errorMessage && (
        <p className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errorMessage}
        </p>
      )}
      {infoMessage && (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-700">
          {infoMessage}
        </p>
      )}
    </div>
  );
}

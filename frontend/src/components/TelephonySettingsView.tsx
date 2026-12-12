import { useCallback, useEffect, useState, type FormEvent } from "react";
import { fetchTelephonyStatus } from "../services/dashboardApi";
import {
  saveTelephonySettings,
  triggerOutboundCall,
} from "../services/telephonyApi";
import type { TelephonyStatusResponse } from "../types/dashboard";

interface Props {
  clinicId: string;
  apiToken: string;
}

export function TelephonySettingsView({ clinicId, apiToken }: Props) {
  const [status, setStatus] = useState<TelephonyStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const [exoPhone, setExoPhone] = useState("");
  const [transferPhone, setTransferPhone] = useState("");
  const [inboundEnabled, setInboundEnabled] = useState(true);
  const [outboundEnabled, setOutboundEnabled] = useState(false);
  const [saving, setSaving] = useState(false);

  const [toNumber, setToNumber] = useState("");
  const [purpose, setPurpose] = useState<
    "confirmation" | "reminder" | "callback" | "followup"
  >("confirmation");
  const [consentVerified, setConsentVerified] = useState(false);
  const [dndChecked, setDndChecked] = useState(false);
  const [calling, setCalling] = useState(false);

  const loadStatus = useCallback(() => {
    setError(null);
    fetchTelephonyStatus(clinicId, apiToken)
      .then((data) => {
        setStatus(data);
        if (data.exotel_phone_number) setExoPhone(data.exotel_phone_number);
        setInboundEnabled(data.inbound_enabled);
        setOutboundEnabled(data.outbound_enabled);
      })
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load status.")
      );
  }, [clinicId, apiToken]);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  const handleSaveSettings = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setSaving(true);
    try {
      await saveTelephonySettings(
        clinicId,
        {
          exotel_phone_number: exoPhone.trim(),
          staff_transfer_number: transferPhone.trim() || null,
          inbound_enabled: inboundEnabled,
          outbound_enabled: outboundEnabled,
        },
        apiToken
      );
      setInfo("Telephony settings saved.");
      loadStatus();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleOutboundCall = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setCalling(true);
    try {
      const res = await triggerOutboundCall(
        {
          clinic_id: clinicId,
          to_number: toNumber.trim(),
          purpose,
          consent_verified: consentVerified,
          dnd_checked: dndChecked,
        },
        apiToken
      );
      setInfo(
        `Outbound call ${res.call_id} initiated (status: ${res.call_status}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start outbound call.");
    } finally {
      setCalling(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">
          Telephony Configuration (Masked)
        </h2>
        <p className="text-xs text-slate-500">
          API keys, tokens, and webhook secrets are strictly backend-only and never exposed here.
        </p>
      </div>

      {error && (
        <p className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>
      )}
      {info && (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-800">{info}</p>
      )}

      {status && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-slate-500">Exotel Credentials</dt>
              <dd className="font-medium text-slate-900">
                {status.exotel_configured ? "Configured" : "Not Configured"} (
                {status.masked_account_sid ?? "N/A"})
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Region Subdomain</dt>
              <dd className="font-mono text-slate-800">{status.subdomain}</dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">ExoPhone Number</dt>
              <dd className="font-mono text-slate-800">
                {status.exotel_phone_number ?? "Not assigned"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Webhook Status</dt>
              <dd className="font-medium text-slate-900">
                {status.webhook_configured ? "Configured" : "Pending Public URL"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Inbound Calling</dt>
              <dd className="font-medium text-slate-900">
                {status.inbound_enabled ? "Enabled" : "Disabled"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Outbound Calling</dt>
              <dd className="font-medium text-slate-900">
                {status.outbound_enabled ? "Enabled" : "Disabled"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Staff Transfer Number</dt>
              <dd className="font-medium text-slate-900">
                {status.staff_transfer_configured ? "Configured" : "Not configured"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-500">Call Recording</dt>
              <dd className="font-medium text-slate-900">
                {status.recording_enabled ? "Enabled" : "Disabled (Privacy Default)"}
              </dd>
            </div>
          </dl>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <form
          onSubmit={handleSaveSettings}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 text-sm"
        >
          <h3 className="font-semibold text-slate-900">Clinic ExoPhone Settings</h3>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Exotel ExoPhone Number
            </label>
            <input
              required
              value={exoPhone}
              onChange={(e) => setExoPhone(e.target.value)}
              placeholder="04440114625"
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Staff Transfer Number (Optional)
            </label>
            <input
              value={transferPhone}
              onChange={(e) => setTransferPhone(e.target.value)}
              placeholder="+919876543210"
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex items-center gap-4 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={inboundEnabled}
                onChange={(e) => setInboundEnabled(e.target.checked)}
              />
              Inbound Enabled
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={outboundEnabled}
                onChange={(e) => setOutboundEnabled(e.target.checked)}
              />
              Outbound Enabled
            </label>
          </div>
          <button
            type="submit"
            disabled={saving}
            className="rounded-md bg-teal-700 px-4 py-1.5 text-xs font-medium text-white hover:bg-teal-800 disabled:opacity-50"
          >
            {saving ? "Saving..." : "Save Telephony Settings"}
          </button>
        </form>

        <form
          onSubmit={handleOutboundCall}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 text-sm"
        >
          <h3 className="font-semibold text-slate-900">
            Place Consented Outbound Call
          </h3>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Destination Phone Number
            </label>
            <input
              required
              value={toNumber}
              onChange={(e) => setToNumber(e.target.value)}
              placeholder="+919876543210"
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-600 mb-1">
              Purpose
            </label>
            <select
              value={purpose}
              onChange={(e) =>
                setPurpose(
                  e.target.value as
                    | "confirmation"
                    | "reminder"
                    | "callback"
                    | "followup"
                )
              }
              className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            >
              <option value="confirmation">Appointment Confirmation</option>
              <option value="reminder">Appointment Reminder</option>
              <option value="callback">Patient Callback</option>
              <option value="followup">Follow-up</option>
            </select>
          </div>
          <div className="flex flex-col gap-1.5 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={consentVerified}
                onChange={(e) => setConsentVerified(e.target.checked)}
              />
              Patient consent verified
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={dndChecked}
                onChange={(e) => setDndChecked(e.target.checked)}
              />
              DND check passed
            </label>
          </div>
          <button
            type="submit"
            disabled={calling || !consentVerified || !dndChecked}
            className="rounded-md bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {calling ? "Calling..." : "Initiate Outbound Call"}
          </button>
        </form>
      </div>
    </div>
  );
}

import { useEffect, useState } from "react";
import { fetchClinicCalls } from "../services/telephonyApi";
import type { CallHistoryItem } from "../types/telephony";

interface PanelProps {
  clinicId?: string;
  apiToken?: string;
}

export function CallHistoryPanel(props: PanelProps = {}) {
  const [clinicId, setClinicId] = useState(props.clinicId ?? "clinic-01");
  const [apiToken, setApiToken] = useState(props.apiToken ?? "");

  useEffect(() => {
    if (props.clinicId !== undefined) setClinicId(props.clinicId);
  }, [props.clinicId]);

  useEffect(() => {
    if (props.apiToken !== undefined) setApiToken(props.apiToken);
  }, [props.apiToken]);
  const [calls, setCalls] = useState<CallHistoryItem[]>([]);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleLoad = async () => {
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const list = await fetchClinicCalls(clinicId.trim(), apiToken);
      setCalls(list);
      setInfoMessage(`Loaded ${list.length} call record(s).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load calls.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-5 space-y-4 text-sm">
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
            Load Call History
          </button>
        </div>
      </div>

      {calls.length > 0 && (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 p-3 text-xs">
          {calls.map((c) => (
            <li key={c.call_id} className="py-2 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-medium text-slate-800">
                  {c.call_direction} — {c.masked_caller_number}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 font-mono">
                  {c.call_status}
                </span>
              </div>
              <p className="font-mono text-slate-500">
                ID: {c.call_id} | Duration: {c.duration_seconds ?? 0}s | Transfer: {c.transfer_status}
              </p>
              <p className="font-mono text-slate-400">Started: {c.started_at}</p>
              {c.last_error && <p className="text-rose-700">Error: {c.last_error}</p>}
            </li>
          ))}
        </ul>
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

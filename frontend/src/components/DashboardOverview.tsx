import { useCallback, useEffect, useState } from "react";
import { fetchDashboardOverview } from "../services/dashboardApi";
import type { DashboardOverviewResponse } from "../types/dashboard";

interface Props {
  clinicId: string;
  apiToken: string;
}

export function DashboardOverview({ clinicId, apiToken }: Props) {
  const [data, setData] = useState<DashboardOverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(() => {
    if (!apiToken.trim()) {
      setData(null);
      setError(null);
      setLoading(false);
      return () => {};
    }
    let active = true;
    setLoading(true);
    setError(null);
    fetchDashboardOverview(clinicId, apiToken)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load overview.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [clinicId, apiToken]);

  useEffect(() => loadOverview(), [loadOverview]);

  if (!apiToken.trim()) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
        Paste your <span className="font-semibold text-slate-900">Session Token</span> in the top bar to load the dashboard for <span className="font-mono">{clinicId}</span>.
      </div>
    );
  }

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        Loading clinic dashboard metrics...
      </div>
    );
  }

  if (error) {
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 flex items-center justify-between gap-3">
        <span>{error} (Ensure clinic &apos;{clinicId}&apos; is configured and your token is valid.)</span>
        <button
          type="button"
          onClick={loadOverview}
          className="shrink-0 rounded-md bg-amber-900 px-3 py-1 text-xs font-medium text-white hover:bg-amber-800"
        >
          Retry
        </button>
      </div>
    );
  }

  if (!data) return null;

  const cards = [
    { label: "Total Patients", value: data.total_patients },
    { label: "Today's Appointments", value: data.todays_appointments },
    { label: "Upcoming", value: data.upcoming_appointments },
    { label: "Completed", value: data.completed_appointments },
    { label: "Cancelled", value: data.cancelled_appointments },
    { label: "Total AI Calls", value: data.total_ai_calls },
    { label: "AI Handled", value: data.successful_ai_calls },
    { label: "Transferred", value: data.transferred_calls },
    { label: "Missed / Failed Calls", value: data.failed_calls },
    { label: "Pending Notifications", value: data.pending_notifications },
  ];

  const maxBar = Math.max(
    1,
    ...data.activity_series.map((p) => Math.max(p.appointments, p.calls))
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">{data.clinic_name}</h2>
          <p className="text-xs text-slate-500">
            Clinic ID: {data.clinic_id} • Timezone: {data.timezone}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {cards.map((card) => (
          <div
            key={card.label}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
          >
            <p className="text-xs font-medium text-slate-500">{card.label}</p>
            <p className="mt-1.5 text-2xl font-semibold text-slate-900">{card.value}</p>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">
            7-Day Appointments &amp; Calls Activity
          </h3>
          <div className="flex items-center gap-4 text-xs text-slate-500">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs bg-teal-600" /> Appointments
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-xs bg-slate-700" /> AI Calls
            </span>
          </div>
        </div>
        <div className="mt-4 grid grid-cols-7 gap-2 items-end h-32">
          {data.activity_series.map((pt) => (
            <div key={pt.date} className="flex flex-col items-center gap-1 h-full justify-end">
              <div className="flex items-end gap-1 h-24 w-full justify-center">
                <div
                  title={`${pt.appointments} appointments`}
                  style={{ height: `${Math.max(4, (pt.appointments / maxBar) * 100)}%` }}
                  className="w-3 rounded-t bg-teal-600"
                />
                <div
                  title={`${pt.calls} calls`}
                  style={{ height: `${Math.max(4, (pt.calls / maxBar) * 100)}%` }}
                  className="w-3 rounded-t bg-slate-700"
                />
              </div>
              <span className="text-[10px] font-mono text-slate-500">{pt.date.slice(5)}</span>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="text-sm font-semibold text-slate-900">Today&apos;s Appointments</h3>
          {data.todays_schedule.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No appointments scheduled for today.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {data.todays_schedule.map((a) => (
                <li key={a.appointment_id} className="flex justify-between py-2">
                  <span className="font-medium text-slate-800">
                    {a.start_time} — {a.patient_name}
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                    {a.appointment_status}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="text-sm font-semibold text-slate-900">Recent Call Activity</h3>
          {data.recent_calls.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No calls recorded yet.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {data.recent_calls.map((c) => (
                <li key={c.call_id} className="flex justify-between py-2">
                  <span className="font-medium text-slate-800">
                    {c.call_direction} • {c.masked_caller_number}
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-700">
                    {c.call_status}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="text-sm font-semibold text-slate-900">Upcoming Appointments</h3>
          {data.upcoming_schedule.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No upcoming appointments.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {data.upcoming_schedule.map((a) => (
                <li key={a.appointment_id} className="flex justify-between py-2">
                  <span className="text-slate-800">
                    {a.appointment_date} {a.start_time} — {a.patient_name}
                  </span>
                  <span className="font-mono text-slate-500">{a.doctor_id}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="text-sm font-semibold text-slate-900">Recent Patients</h3>
          {data.recent_patients.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No patients registered yet.</p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-100 text-xs">
              {data.recent_patients.map((p) => (
                <li key={p.patient_id} className="flex justify-between py-2">
                  <span className="font-medium text-slate-800">{p.patient_name}</span>
                  <span className="font-mono text-slate-500">{p.masked_phone}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import {
  fetchClinicAppointments,
  updateAppointmentStatus,
} from "../services/dashboardApi";
import type { AppointmentRecord } from "../types/appointment";
import { AppointmentTesterPanel } from "./AppointmentTesterPanel";

interface Props {
  clinicId: string;
  apiToken: string;
}

export function AppointmentsManager({ clinicId, apiToken }: Props) {
  const [items, setItems] = useState<AppointmentRecord[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const limit = 15;

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [dateFilter, setDateFilter] = useState("");
  const [showBookForm, setShowBookForm] = useState(false);
  const [confirmTarget, setConfirmTarget] = useState<{
    id: string;
    action: "CONFIRMED" | "CANCELLED";
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchClinicAppointments(
      clinicId,
      {
        search: search || undefined,
        status: statusFilter || undefined,
        date: dateFilter || undefined,
        limit,
        offset,
      },
      apiToken
    )
      .then((res) => {
        setItems(res.items);
        setTotal(res.total);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load appointments.");
      })
      .finally(() => setLoading(false));
  }, [clinicId, apiToken, search, statusFilter, dateFilter, offset]);

  useEffect(() => {
    load();
  }, [load]);

  const handleStatusChange = async () => {
    if (!confirmTarget) return;
    try {
      await updateAppointmentStatus(
        clinicId,
        confirmTarget.id,
        confirmTarget.action,
        apiToken
      );
      setConfirmTarget(null);
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold text-slate-900">Appointments</h2>
        <button
          type="button"
          onClick={() => setShowBookForm((prev) => !prev)}
          className="rounded-lg bg-teal-700 px-3.5 py-2 text-xs font-medium text-white hover:bg-teal-800"
        >
          {showBookForm ? "Hide Booking Form" : "+ New Appointment"}
        </button>
      </div>

      {showBookForm && (
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <AppointmentTesterPanel />
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <input
            value={search}
            onChange={(e) => {
              setOffset(0);
              setSearch(e.target.value);
            }}
            placeholder="Search patient name or phone..."
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm sm:col-span-2"
          />
          <input
            type="date"
            value={dateFilter}
            onChange={(e) => {
              setOffset(0);
              setDateFilter(e.target.value);
            }}
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
          <select
            value={statusFilter}
            onChange={(e) => {
              setOffset(0);
              setStatusFilter(e.target.value);
            }}
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          >
            <option value="">All statuses</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="PENDING">PENDING</option>
            <option value="COMPLETED">COMPLETED</option>
            <option value="CANCELLED">CANCELLED</option>
          </select>
        </div>

        {error && (
          <p className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>
        )}

        {loading ? (
          <p className="py-6 text-center text-xs text-slate-500">Loading appointments...</p>
        ) : items.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-500">
            No appointments match the current filters.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500 uppercase">
                <tr>
                  <th className="py-2 pr-3">Date &amp; Time</th>
                  <th className="py-2 pr-3">Patient</th>
                  <th className="py-2 pr-3">Doctor</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((a) => (
                  <tr key={a.appointment_id}>
                    <td className="py-2.5 pr-3 font-mono text-slate-700">
                      {a.appointment_date} {a.start_time}–{a.end_time}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span className="font-medium text-slate-900">{a.patient_name}</span>
                      <span className="block text-slate-500">{a.patient_phone}</span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-700">{a.doctor_id}</td>
                    <td className="py-2.5 pr-3">
                      <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-slate-800">
                        {a.appointment_status}
                      </span>
                    </td>
                    <td className="py-2.5 text-right space-x-2">
                      {a.appointment_status !== "CONFIRMED" &&
                        a.appointment_status !== "CANCELLED" && (
                          <button
                            type="button"
                            onClick={() =>
                              setConfirmTarget({ id: a.appointment_id, action: "CONFIRMED" })
                            }
                            className="rounded border border-emerald-300 px-2 py-1 text-emerald-700 hover:bg-emerald-50"
                          >
                            Confirm
                          </button>
                        )}
                      {a.appointment_status !== "CANCELLED" && (
                        <button
                          type="button"
                          onClick={() =>
                            setConfirmTarget({ id: a.appointment_id, action: "CANCELLED" })
                          }
                          className="rounded border border-rose-300 px-2 py-1 text-rose-700 hover:bg-rose-50"
                        >
                          Cancel
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
          <span>
            Showing {items.length} of {total}
          </span>
          <div className="space-x-2">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - limit))}
              className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={offset + limit >= total}
              onClick={() => setOffset(offset + limit)}
              className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {confirmTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="w-full max-w-sm rounded-xl bg-white p-5 shadow-lg">
            <h3 className="text-sm font-semibold text-slate-900">
              Confirm Status Update
            </h3>
            <p className="mt-2 text-xs text-slate-600">
              Set appointment <span className="font-mono">{confirmTarget.id}</span> to{" "}
              <span className="font-semibold">{confirmTarget.action}</span>?
            </p>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmTarget(null)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-xs"
              >
                Back
              </button>
              <button
                type="button"
                onClick={handleStatusChange}
                className="rounded-md bg-slate-900 px-3 py-1.5 text-xs text-white"
              >
                Confirm
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

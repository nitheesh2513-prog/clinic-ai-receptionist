import { useEffect, useState } from "react";
import { AppointmentsManager } from "./components/AppointmentsManager";
import { CallHistoryPanel } from "./components/CallHistoryPanel";
import { ClinicConfigPanel } from "./components/ClinicConfigPanel";
import { DashboardOverview } from "./components/DashboardOverview";
import { NotificationsPanel } from "./components/NotificationsPanel";
import { PatientManagerPanel } from "./components/PatientManagerPanel";
import { ReceptionistSettingsView } from "./components/ReceptionistSettingsView";
import { TelephonySettingsView } from "./components/TelephonySettingsView";
import { fetchAuthMe } from "./services/dashboardApi";
import type { AuthMeResponse } from "./types/dashboard";

type NavSection =
  | "overview"
  | "appointments"
  | "patients"
  | "clinic"
  | "receptionist"
  | "calls"
  | "notifications"
  | "telephony";

const NAV_ITEMS: { id: NavSection; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "appointments", label: "Appointments" },
  { id: "patients", label: "Patients" },
  { id: "clinic", label: "Doctors & Clinic" },
  { id: "receptionist", label: "AI Receptionist" },
  { id: "calls", label: "Calls" },
  { id: "notifications", label: "Notifications" },
  { id: "telephony", label: "Telephony" },
];

export function App() {
  const [section, setSection] = useState<NavSection>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [clinicId, setClinicId] = useState(
    () => sessionStorage.getItem("clinic_id") ?? "clinic-01"
  );
  const [apiToken, setApiToken] = useState(
    () => sessionStorage.getItem("session_token") ?? ""
  );
  const [authInfo, setAuthInfo] = useState<AuthMeResponse | null>(null);

  useEffect(() => {
    sessionStorage.setItem("clinic_id", clinicId);
  }, [clinicId]);

  useEffect(() => {
    sessionStorage.setItem("session_token", apiToken);
  }, [apiToken]);

  useEffect(() => {
    if (!apiToken.trim()) {
      setAuthInfo(null);
      return;
    }
    fetchAuthMe(apiToken)
      .then(setAuthInfo)
      .catch(() => setAuthInfo(null));
  }, [apiToken]);

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col md:flex-row">
      {/* Mobile Header */}
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 md:hidden">
        <span className="text-sm font-semibold text-slate-900">Clinic AI SaaS</span>
        <button
          type="button"
          onClick={() => setMobileMenuOpen((v) => !v)}
          className="rounded-md border border-slate-300 px-2.5 py-1 text-xs"
        >
          {mobileMenuOpen ? "Close" : "Menu"}
        </button>
      </header>

      {/* Sidebar */}
      <aside
        className={`${
          mobileMenuOpen ? "block" : "hidden"
        } md:block border-r border-slate-200 bg-white ${
          sidebarCollapsed ? "md:w-16" : "md:w-60"
        } shrink-0 transition-all`}
      >
        <div className="hidden md:flex items-center justify-between border-b border-slate-200 px-4 py-4">
          {!sidebarCollapsed && (
            <span className="text-sm font-bold tracking-tight text-teal-800">
              Clinic AI Receptionist
            </span>
          )}
          <button
            type="button"
            onClick={() => setSidebarCollapsed((v) => !v)}
            className="rounded border border-slate-200 px-1.5 py-0.5 text-xs text-slate-500 hover:bg-slate-50"
            title="Toggle sidebar"
          >
            {sidebarCollapsed ? "»" : "«"}
          </button>
        </div>

        <nav className="p-2 space-y-1">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setSection(item.id);
                setMobileMenuOpen(false);
              }}
              className={`w-full flex items-center rounded-lg px-3 py-2 text-left text-xs font-medium ${
                section === item.id
                  ? "bg-teal-50 text-teal-900 border border-teal-200"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {sidebarCollapsed ? item.label.slice(0, 2) : item.label}
            </button>
          ))}
        </nav>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <div className="border-b border-slate-200 bg-white px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <span className="font-medium text-slate-500">Clinic:</span>
              <input
                value={clinicId}
                onChange={(e) => setClinicId(e.target.value)}
                className="rounded-md border border-slate-300 px-2.5 py-1 font-mono text-xs w-32"
              />
            </label>
            <label className="inline-flex items-center gap-1.5">
              <span className="font-medium text-slate-500">Session Token:</span>
              <input
                type="password"
                value={apiToken}
                onChange={(e) => setApiToken(e.target.value)}
                placeholder="Bearer or X-API-Key"
                className="rounded-md border border-slate-300 px-2.5 py-1 text-xs w-44"
              />
            </label>
          </div>
          <div className="text-xs text-slate-500">
            {authInfo ? (
              <span className="rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-emerald-800 font-medium">
                {authInfo.user_id} ({authInfo.role})
              </span>
            ) : (
              <span className="rounded-full bg-amber-50 border border-amber-200 px-2.5 py-1 text-amber-800">
                Unauthenticated
              </span>
            )}
          </div>
        </div>

        <main className="flex-1 p-6 max-w-6xl w-full mx-auto">
          {section === "overview" && (
            <DashboardOverview clinicId={clinicId} apiToken={apiToken} />
          )}
          {section === "appointments" && (
            <AppointmentsManager clinicId={clinicId} apiToken={apiToken} />
          )}
          {section === "patients" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-semibold text-slate-900">Patient Management</h2>
              <PatientManagerPanel clinicId={clinicId} apiToken={apiToken} />
            </div>
          )}
          {section === "clinic" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-semibold text-slate-900">Doctors &amp; Clinic Settings</h2>
              <ClinicConfigPanel clinicId={clinicId} apiToken={apiToken} />
            </div>
          )}
          {section === "receptionist" && (
            <ReceptionistSettingsView clinicId={clinicId} apiToken={apiToken} />
          )}
          {section === "calls" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-semibold text-slate-900">Call History</h2>
              <CallHistoryPanel clinicId={clinicId} apiToken={apiToken} />
            </div>
          )}
          {section === "notifications" && (
            <div className="rounded-xl border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-semibold text-slate-900">Notification Management</h2>
              <NotificationsPanel clinicId={clinicId} apiToken={apiToken} />
            </div>
          )}
          {section === "telephony" && (
            <TelephonySettingsView clinicId={clinicId} apiToken={apiToken} />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;

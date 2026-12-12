import { useEffect, useState, type FormEvent } from "react";
import {
  fetchPatientAppointments,
  fetchPatientProfile,
  registerPatient,
  searchPatients,
  updatePatientProfile,
} from "../services/patientApi";
import type { AppointmentRecord } from "../types/appointment";
import type { PatientRecord, PatientSearchResult } from "../types/patient";

interface PanelProps {
  clinicId?: string;
  apiToken?: string;
}

export function PatientManagerPanel(props: PanelProps = {}) {
  const [clinicId, setClinicId] = useState(props.clinicId ?? "clinic-01");
  const [apiToken, setApiToken] = useState(props.apiToken ?? "");

  useEffect(() => {
    if (props.clinicId !== undefined) setClinicId(props.clinicId);
  }, [props.clinicId]);

  useEffect(() => {
    if (props.apiToken !== undefined) setApiToken(props.apiToken);
  }, [props.apiToken]);
  const [regName, setRegName] = useState("");
  const [regPhone, setRegPhone] = useState("");
  const [regEmail, setRegEmail] = useState("");

  const [searchQuery, setSearchQuery] = useState("");
  const [searchType, setSearchType] = useState<"patient_name" | "phone_number" | "patient_id">("patient_name");
  const [patients, setPatients] = useState<PatientSearchResult[]>([]);

  const [selectedProfile, setSelectedProfile] = useState<PatientRecord | null>(null);
  const [editName, setEditName] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [upcoming, setUpcoming] = useState<AppointmentRecord[]>([]);
  const [history, setHistory] = useState<AppointmentRecord[]>([]);

  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleRegister = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    setInfoMessage(null);
    if (regName.trim().length < 2 || regPhone.trim().length < 7) {
      setErrorMessage("Enter a valid patient name and phone number.");
      return;
    }
    setBusy(true);
    try {
      const res = await registerPatient(
        clinicId.trim(),
        {
          patient_name: regName.trim(),
          phone_number: regPhone.trim(),
          email: regEmail.trim() || null,
        },
        apiToken
      );
      setInfoMessage(
        `${res.status}: ${res.patient.patient_name} (${res.patient.patient_id})`
      );
      setPatients((prev) => {
        const exists = prev.some((p) => p.patient_id === res.patient.patient_id);
        return exists ? prev : [res.patient, ...prev];
      });
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Registration failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSearch = async () => {
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const queryObj =
        searchQuery.trim()
          ? { [searchType]: searchQuery.trim() }
          : {};
      const list = await searchPatients(clinicId.trim(), queryObj, apiToken);
      setPatients(list);
      setInfoMessage(`Found ${list.length} patient(s).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleSelectPatient = async (patientId: string) => {
    setErrorMessage(null);
    setBusy(true);
    try {
      const [prof, upRes, histRes] = await Promise.all([
        fetchPatientProfile(clinicId.trim(), patientId, apiToken, true),
        fetchPatientAppointments(clinicId.trim(), patientId, "upcoming", apiToken, true),
        fetchPatientAppointments(clinicId.trim(), patientId, "history", apiToken, true),
      ]);
      setSelectedProfile(prof);
      setEditName(prof.patient_name);
      setEditEmail(prof.email ?? "");
      setUpcoming(upRes.appointments);
      setHistory(histRes.appointments);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load patient.");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateProfile = async () => {
    if (!selectedProfile) return;
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const updated = await updatePatientProfile(
        clinicId.trim(),
        selectedProfile.patient_id,
        {
          patient_name: editName.trim() || null,
          email: editEmail.trim() || null,
        },
        apiToken,
        true
      );
      setSelectedProfile(updated);
      setInfoMessage(`Updated profile for ${updated.patient_id}.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Update failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mt-5 space-y-5 text-sm">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
      </div>

      <form onSubmit={handleRegister} className="rounded-lg border border-slate-200 p-3 space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          Register Patient
        </h2>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <input
            value={regName}
            onChange={(e) => setRegName(e.target.value)}
            placeholder="Patient Name *"
            className="rounded-md border border-slate-300 px-2.5 py-1.5"
          />
          <input
            value={regPhone}
            onChange={(e) => setRegPhone(e.target.value)}
            placeholder="Phone (+91...) *"
            className="rounded-md border border-slate-300 px-2.5 py-1.5"
          />
          <input
            value={regEmail}
            onChange={(e) => setRegEmail(e.target.value)}
            placeholder="Email (optional)"
            className="rounded-md border border-slate-300 px-2.5 py-1.5"
          />
        </div>
        <button
          type="submit"
          disabled={busy}
          className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Register / Check Existing
        </button>
      </form>

      <div className="rounded-lg border border-slate-200 p-3 space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
          Search Patients
        </h2>
        <div className="flex flex-wrap gap-2">
          <select
            value={searchType}
            onChange={(e) =>
              setSearchType(e.target.value as "patient_name" | "phone_number" | "patient_id")
            }
            className="rounded-md border border-slate-300 px-2.5 py-1.5 text-xs"
          >
            <option value="patient_name">Name</option>
            <option value="phone_number">Phone</option>
            <option value="patient_id">Patient ID</option>
          </select>
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Leave empty to list all"
            className="flex-1 rounded-md border border-slate-300 px-2.5 py-1.5"
          />
          <button
            type="button"
            onClick={handleSearch}
            disabled={busy}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Search
          </button>
        </div>

        {patients.length > 0 && (
          <ul className="divide-y divide-slate-200 border-t border-slate-200 pt-2">
            {patients.map((p) => (
              <li key={p.patient_id} className="flex items-center justify-between py-2 text-xs">
                <div>
                  <span className="font-medium text-slate-800">{p.patient_name}</span>{" "}
                  <span className="font-mono text-slate-500">({p.patient_id})</span>
                  <span className="ml-2 text-slate-500">{p.masked_phone}</span>
                </div>
                <button
                  type="button"
                  onClick={() => handleSelectPatient(p.patient_id)}
                  className="rounded border border-slate-300 px-2 py-1 text-slate-700 hover:bg-slate-50"
                >
                  View Profile
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {selectedProfile && (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-slate-800">
              Profile: {selectedProfile.patient_id} ({selectedProfile.phone_number})
            </span>
            <span className="rounded bg-emerald-100 px-2 py-0.5 text-emerald-800">
              {selectedProfile.patient_status}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <input
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5"
            />
            <input
              value={editEmail}
              onChange={(e) => setEditEmail(e.target.value)}
              placeholder="Email"
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1.5"
            />
          </div>
          <button
            type="button"
            onClick={handleUpdateProfile}
            disabled={busy}
            className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            Save Profile Changes
          </button>

          <div className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-2">
            <div>
              <h3 className="font-semibold text-slate-700">Upcoming ({upcoming.length})</h3>
              {upcoming.map((a) => (
                <p key={a.appointment_id} className="mt-1 font-mono text-slate-600">
                  {a.appointment_date} {a.start_time} ({a.appointment_id})
                </p>
              ))}
            </div>
            <div>
              <h3 className="font-semibold text-slate-700">History ({history.length})</h3>
              {history.map((a) => (
                <p key={a.appointment_id} className="mt-1 font-mono text-slate-600">
                  {a.appointment_date} {a.start_time} [{a.appointment_status}]
                </p>
              ))}
            </div>
          </div>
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

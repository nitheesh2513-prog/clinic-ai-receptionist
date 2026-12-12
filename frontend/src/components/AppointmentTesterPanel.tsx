import { useState, type FormEvent } from "react";
import {
  createAppointment,
  fetchClinicDoctors,
  fetchDoctorAvailability,
} from "../services/appointmentApi";
import type {
  AppointmentRecord,
  AvailabilitySlot,
} from "../types/appointment";
import type { ClinicDoctorItem } from "../types/clinic";

export function AppointmentTesterPanel() {
  const [apiToken, setApiToken] = useState("");
  const [clinicId, setClinicId] = useState("clinic-01");
  const [speciality, setSpeciality] = useState("");
  const [doctors, setDoctors] = useState<ClinicDoctorItem[]>([]);
  const [selectedDoctorId, setSelectedDoctorId] = useState("");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [slots, setSlots] = useState<AvailabilitySlot[]>([]);
  const [selectedSlot, setSelectedSlot] = useState("");
  const [patientName, setPatientName] = useState("");
  const [patientPhone, setPatientPhone] = useState("");
  const [reason, setReason] = useState("");
  const [confirmation, setConfirmation] = useState<AppointmentRecord | null>(null);
  const [infoMessage, setInfoMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleLoadDoctors = async () => {
    setErrorMessage(null);
    setInfoMessage(null);
    setBusy(true);
    try {
      const list = await fetchClinicDoctors(clinicId.trim(), speciality, apiToken);
      setDoctors(list);
      if (list[0]) {
        setSelectedDoctorId(list[0].doctor_id);
        setInfoMessage(`Found ${list.length} doctor(s).`);
      } else {
        setSelectedDoctorId("");
        setSlots([]);
        setInfoMessage("No matching doctors found for this clinic.");
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load doctors.");
    } finally {
      setBusy(false);
    }
  };

  const handleCheckAvailability = async () => {
    setErrorMessage(null);
    setInfoMessage(null);
    setConfirmation(null);
    if (!selectedDoctorId) {
      setErrorMessage("Select a doctor first.");
      return;
    }
    setBusy(true);
    try {
      const res = await fetchDoctorAvailability(
        clinicId.trim(),
        selectedDoctorId,
        date,
        apiToken
      );
      setSlots(res.available_slots);
      setSelectedSlot(res.available_slots[0]?.start_time ?? "");
      if (res.message) {
        setInfoMessage(res.message);
      } else {
        setInfoMessage(
          `${res.available_slots.length} slot(s) available for ${res.doctor_name} (${res.timezone}).`
        );
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to check availability.");
    } finally {
      setBusy(false);
    }
  };

  const handleBook = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    setInfoMessage(null);
    setConfirmation(null);

    if (!selectedDoctorId || !selectedSlot) {
      setErrorMessage("Select a doctor and an available time slot.");
      return;
    }
    if (patientName.trim().length < 2) {
      setErrorMessage("Enter a valid patient name.");
      return;
    }
    if (patientPhone.trim().length < 7) {
      setErrorMessage("Enter a valid patient phone number.");
      return;
    }

    setBusy(true);
    try {
      const booked = await createAppointment(
        clinicId.trim(),
        {
          doctor_id: selectedDoctorId,
          patient_name: patientName.trim(),
          patient_phone: patientPhone.trim(),
          appointment_date: date,
          start_time: selectedSlot,
          reason_for_visit: reason.trim() || null,
        },
        apiToken
      );
      setConfirmation(booked);
      setSlots((prev) => prev.filter((s) => s.start_time !== selectedSlot));
      setSelectedSlot("");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Booking failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={handleBook} className="mt-5 space-y-4 text-sm">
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
          <span className="text-xs font-medium text-slate-600">Speciality Filter</span>
          <input
            value={speciality}
            onChange={(e) => setSpeciality(e.target.value)}
            placeholder="Optional"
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

      <div className="flex flex-wrap items-end gap-3">
        <button
          type="button"
          onClick={handleLoadDoctors}
          disabled={busy}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Load Doctors
        </button>

        <label className="block flex-1 min-w-[160px]">
          <span className="text-xs font-medium text-slate-600">Doctor</span>
          <select
            value={selectedDoctorId}
            onChange={(e) => setSelectedDoctorId(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-2.5 py-1.5"
          >
            <option value="">-- Select doctor --</option>
            {doctors.map((d) => (
              <option key={d.doctor_id} value={d.doctor_id}>
                {d.name} ({d.speciality})
              </option>
            ))}
          </select>
        </label>

        <label className="block">
          <span className="text-xs font-medium text-slate-600">Date</span>
          <input
            type="date"
            value={date}
            onChange={(e) => setDate(e.target.value)}
            className="mt-1 rounded-md border border-slate-300 px-2.5 py-1.5"
          />
        </label>

        <button
          type="button"
          onClick={handleCheckAvailability}
          disabled={busy || !selectedDoctorId}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          Check Slots
        </button>
      </div>

      {slots.length > 0 && (
        <div>
          <span className="text-xs font-medium text-slate-600">Available Slots</span>
          <div className="mt-1.5 flex flex-wrap gap-2">
            {slots.map((slot) => (
              <button
                key={slot.start_time}
                type="button"
                onClick={() => setSelectedSlot(slot.start_time)}
                className={`rounded-md border px-2.5 py-1 text-xs font-mono ${
                  selectedSlot === slot.start_time
                    ? "border-slate-900 bg-slate-900 text-white"
                    : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                }`}
              >
                {slot.start_time}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Patient Name *</span>
          <input
            value={patientName}
            onChange={(e) => setPatientName(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Patient Phone *</span>
          <input
            value={patientPhone}
            onChange={(e) => setPatientPhone(e.target.value)}
            placeholder="+91 9876543210"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-slate-600">Reason (optional)</span>
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
          />
        </label>
      </div>

      {errorMessage && (
        <p className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errorMessage}
        </p>
      )}
      {infoMessage && (
        <p className="rounded-md bg-slate-100 px-3 py-2 text-xs text-slate-700">
          {infoMessage}
        </p>
      )}
      {confirmation && (
        <div className="rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
          <p className="font-semibold">
            Confirmed: {confirmation.appointment_id}
          </p>
          <p className="mt-1">
            {confirmation.patient_name} — {confirmation.appointment_date} at{" "}
            {confirmation.start_time}–{confirmation.end_time} ({confirmation.timezone})
          </p>
        </div>
      )}

      <button
        type="submit"
        disabled={busy || !selectedSlot}
        className="rounded-md bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
      >
        {busy ? "Booking..." : "Book Appointment"}
      </button>
    </form>
  );
}

import type { AppointmentRecord } from "./appointment";

export type PatientGender = "female" | "male" | "other" | "prefer_not_to_say";

export interface PatientCreateRequest {
  patient_name: string;
  phone_number: string;
  email?: string | null;
  date_of_birth?: string | null;
  gender?: PatientGender | null;
}

export interface PatientUpdateRequest {
  patient_name?: string | null;
  phone_number?: string | null;
  email?: string | null;
  date_of_birth?: string | null;
  gender?: PatientGender | null;
}

export interface PatientSearchResult {
  patient_id: string;
  clinic_id: string;
  patient_name: string;
  masked_phone: string;
  patient_status: string;
}

export interface PatientRegistrationResponse {
  status: "CREATED" | "EXISTING";
  patient: PatientSearchResult;
}

export interface PatientRecord {
  patient_id: string;
  clinic_id: string;
  patient_name: string;
  phone_number: string;
  email?: string | null;
  date_of_birth?: string | null;
  gender?: PatientGender | null;
  patient_status: string;
  created_at: string;
  updated_at: string;
}

export interface PatientAppointmentsResponse {
  clinic_id: string;
  patient_id: string;
  category: "upcoming" | "history" | "all";
  appointments: AppointmentRecord[];
}

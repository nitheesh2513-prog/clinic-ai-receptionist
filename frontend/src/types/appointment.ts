export interface AvailabilitySlot {
  start_time: string;
  end_time: string;
  is_available: boolean;
}

export interface DoctorAvailabilityResponse {
  clinic_id: string;
  doctor_id: string;
  doctor_name: string;
  speciality: string;
  date: string;
  timezone: string;
  schedule_configured: boolean;
  available_slots: AvailabilitySlot[];
  message?: string | null;
}

export interface AppointmentCreateRequest {
  doctor_id: string;
  patient_name: string;
  patient_phone: string;
  appointment_date: string;
  start_time: string;
  reason_for_visit?: string | null;
}

export interface AppointmentRecord {
  appointment_id: string;
  clinic_id: string;
  doctor_id: string;
  patient_name: string;
  patient_phone: string;
  appointment_date: string;
  start_time: string;
  end_time: string;
  appointment_status: string;
  reason_for_visit?: string | null;
  timezone: string;
  created_at: string;
  updated_at: string;
}

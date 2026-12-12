import type { AppointmentRecord } from "./appointment";
import type { PatientSearchResult } from "./patient";
import type { CallHistoryItem } from "./telephony";

export interface DashboardActivityPoint {
  date: string;
  appointments: number;
  calls: number;
}

export interface DashboardOverviewResponse {
  clinic_id: string;
  clinic_name: string;
  timezone: string;
  total_patients: number;
  todays_appointments: number;
  upcoming_appointments: number;
  completed_appointments: number;
  cancelled_appointments: number;
  total_ai_calls: number;
  successful_ai_calls: number;
  transferred_calls: number;
  failed_calls: number;
  pending_notifications: number;
  todays_schedule: AppointmentRecord[];
  upcoming_schedule: AppointmentRecord[];
  recent_calls: CallHistoryItem[];
  recent_patients: PatientSearchResult[];
  activity_series: DashboardActivityPoint[];
}

export interface PaginatedAppointmentsResponse {
  total: number;
  limit: number;
  offset: number;
  items: AppointmentRecord[];
}

export interface TelephonyStatusResponse {
  clinic_id: string;
  exotel_configured: boolean;
  subdomain: string;
  masked_account_sid?: string | null;
  webhook_configured: boolean;
  exotel_phone_number?: string | null;
  enabled: boolean;
  inbound_enabled: boolean;
  outbound_enabled: boolean;
  staff_transfer_configured: boolean;
  recording_enabled: boolean;
}

export interface AuthMeResponse {
  user_id: string;
  role: string;
  clinic_ids: string[];
}

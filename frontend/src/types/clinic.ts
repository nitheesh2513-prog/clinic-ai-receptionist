export type SupportedLanguage = "ta" | "ta-en" | "en";

export type DayOfWeek =
  | "monday"
  | "tuesday"
  | "wednesday"
  | "thursday"
  | "friday"
  | "saturday"
  | "sunday";

export interface OperatingHoursEntry {
  day: DayOfWeek;
  is_open: boolean;
  open_time?: string | null;
  close_time?: string | null;
  lunch_break_start?: string | null;
  lunch_break_end?: string | null;
}

export interface ClinicServiceItem {
  name: string;
  description: string;
  speciality: string;
  consultation_fee?: string | null;
  additional_info?: string | null;
  is_offered: boolean;
}

export interface ClinicDoctorItem {
  doctor_id: string;
  name: string;
  speciality: string;
  qualification?: string | null;
  experience?: string | null;
  languages_spoken: string[];
  consultation_fee?: string | null;
  description?: string | null;
}

export interface ReceptionistPersonalityConfig {
  receptionist_name?: string | null;
  tone_traits: string[];
  greeting_style?: string | null;
  supported_languages: SupportedLanguage[];
  ask_one_question_at_a_time: boolean;
  avoid_repetitive_greetings: boolean;
}

export interface ClinicConfig {
  clinic_id: string;
  name: string;
  description: string;
  clinic_type: string;
  address?: string | null;
  city?: string | null;
  state?: string | null;
  country?: string | null;
  contact_phone?: string | null;
  email?: string | null;
  website?: string | null;
  operating_hours: OperatingHoursEntry[];
  weekly_holidays: string[];
  special_holidays: string[];
  emergency_contact?: string | null;
  services: ClinicServiceItem[];
  doctors: ClinicDoctorItem[];
  personality: ReceptionistPersonalityConfig;
}

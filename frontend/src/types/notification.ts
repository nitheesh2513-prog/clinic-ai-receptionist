export type NotificationStatus =
  | "PENDING"
  | "PROCESSING"
  | "SENT"
  | "FAILED"
  | "CANCELLED";

export type NotificationChannel = "mock" | "sms" | "whatsapp";

export interface NotificationRecord {
  notification_id: string;
  clinic_id: string;
  patient_id?: string | null;
  appointment_id: string;
  notification_type: string;
  channel: NotificationChannel;
  recipient: string;
  message: string;
  scheduled_at: string;
  sent_at?: string | null;
  status: NotificationStatus;
  retry_count: number;
  last_error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ClinicNotificationSettings {
  clinic_id: string;
  confirmations_enabled: boolean;
  reminder_24h_enabled: boolean;
  reminder_2h_enabled: boolean;
  timezone: string;
  channel: NotificationChannel;
  max_retries: number;
  template_language: "en" | "ta" | "ta-en";
}

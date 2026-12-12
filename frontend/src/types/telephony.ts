export interface CallHistoryItem {
  call_id: string;
  clinic_id: string;
  exotel_call_sid: string;
  masked_caller_number: string;
  destination_number: string;
  call_direction: "INBOUND" | "OUTBOUND";
  call_status: string;
  duration_seconds?: number | null;
  transfer_status: string;
  last_error?: string | null;
  started_at: string;
}

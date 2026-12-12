-- Phase 8: Persistent Clinic Telephony Settings & Call Sessions

CREATE TABLE IF NOT EXISTS clinic_telephony_settings (
    clinic_id TEXT PRIMARY KEY,
    exotel_account_ref TEXT NULL,
    exotel_phone_number TEXT UNIQUE NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    inbound_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    outbound_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    staff_transfer_number TEXT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    business_hours TEXT NULL,
    after_hours_message TEXT NULL,
    recording_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_sessions (
    call_id TEXT PRIMARY KEY,
    clinic_id TEXT NOT NULL,
    exotel_call_sid TEXT UNIQUE NOT NULL,
    caller_number TEXT NOT NULL,
    destination_number TEXT NOT NULL,
    call_direction TEXT NOT NULL,
    call_status TEXT NOT NULL DEFAULT 'INITIATED',
    session_id TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    answered_at TIMESTAMPTZ NULL,
    ended_at TIMESTAMPTZ NULL,
    duration_seconds INTEGER NULL,
    transfer_status TEXT NOT NULL DEFAULT 'NONE',
    last_error TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_call_sessions_clinic_started
    ON call_sessions (clinic_id, started_at DESC);

ALTER TABLE clinic_telephony_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE call_sessions ENABLE ROW LEVEL SECURITY;

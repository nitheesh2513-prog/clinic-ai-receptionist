-- Phase 7: Persistent Notification Jobs & Per-Clinic Notification Settings

CREATE TABLE IF NOT EXISTS clinic_notification_settings (
    clinic_id TEXT PRIMARY KEY,
    confirmations_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    reminder_24h_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    reminder_2h_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    channel TEXT NOT NULL DEFAULT 'mock',
    max_retries INTEGER NOT NULL DEFAULT 3,
    templates JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id TEXT PRIMARY KEY,
    clinic_id TEXT NOT NULL,
    patient_id TEXT NULL,
    appointment_id TEXT NOT NULL,
    notification_type TEXT NOT NULL,
    channel TEXT NOT NULL,
    recipient TEXT NOT NULL,
    message TEXT NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    sent_at TIMESTAMPTZ NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_notifications_appt_type_channel
        UNIQUE (appointment_id, notification_type, channel)
);

CREATE INDEX IF NOT EXISTS idx_notifications_due_jobs
    ON notifications (status, scheduled_at);

CREATE INDEX IF NOT EXISTS idx_notifications_clinic_appt
    ON notifications (clinic_id, appointment_id);

CREATE INDEX IF NOT EXISTS idx_notifications_clinic_created
    ON notifications (clinic_id, created_at DESC);

ALTER TABLE clinic_notification_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;

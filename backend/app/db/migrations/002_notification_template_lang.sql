ALTER TABLE clinic_notification_settings
    ADD COLUMN IF NOT EXISTS template_language TEXT NOT NULL DEFAULT 'en';

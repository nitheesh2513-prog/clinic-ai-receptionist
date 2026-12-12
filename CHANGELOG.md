# Changelog

All notable changes to this project will be documented in this file.

## [0.10.0] - Phase 10: Production Deployment, Security & Optimization
### Added
- Added `validate_production_settings()`, `ENABLE_IN_PROCESS_WORKER`, and `NOTIFICATION_WORKER_POLL_SECONDS` to `backend/app/core/config.py`.
- Added security response headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`) in `backend/app/main.py` and dependency readiness endpoint `GET /health/ready` in `backend/app/api/routes/health.py`.
- Added standalone durable worker entrypoint `backend/app/jobs/run_worker.py` (`python -m app.jobs.run_worker`).
- Added multi-stage non-root `backend/Dockerfile`, `frontend/Dockerfile` with `frontend/nginx.conf`, `docker-compose.yml`, and root `.dockerignore`.
- Added `DEPLOYMENT.md` covering production architecture, cost estimates, Supabase backup/recovery, Exotel WebSocket checklist, observability, and staged deployment.
- Added Phase 10 integration tests in `backend/tests/integration/test_production_readiness.py`.

## [0.9.0] - Phase 9: Production-Ready Clinic Admin Dashboard
### Added
- Added HMAC-SHA256 signed token authentication and clinic-scoped RBAC (`owner`, `admin`, `receptionist`) in `backend/app/auth/rbac.py` and `AUTH_SECRET_KEY` setting.
- Added `/api/v1/auth/me`, `/api/v1/clinics/{clinic_id}/dashboard/overview`, paginated `/appointments`, `/appointments/{id}/status` (confirm/cancel with automatic notification cancellation), and masked `/telephony/status` in `backend/app/api/routes/dashboard.py`.
- Built responsive healthcare SaaS dashboard in `frontend/src/` with collapsible sidebar (`Overview`, `Appointments`, `Patients`, `Doctors & Clinic`, `AI Receptionist`, `Calls`, `Notifications`, `Telephony`), 7-day activity chart, and confirmation dialogs.
- Added Phase 9 integration tests for dashboard metrics, pagination, cancellation, secret masking, and cross-clinic RBAC enforcement.

## [0.8.0] - Phase 8: Exotel Inbound & Outbound Telephony Integration
### Added
- Added PostgreSQL migration `003_telephony.sql` for `clinic_telephony_settings` and `call_sessions` (applied to Supabase PostgreSQL).
- Added Exotel v1 REST adapter (`backend/app/integrations/telephony/exotel_client.py`) using HTTP Basic Auth against `Calls/connect.json`.
- Added `PostgresCallSessionRepository` and `InMemoryCallSessionRepository` (`backend/app/services/call_session_repository.py`) with `exotel_call_sid` deduplication and clinic isolation.
- Implemented `TelephonyService` (`backend/app/services/telephony_service.py`) for inbound webhooks, status callbacks, consented/DND-checked outbound calls, and staff call transfers.
- Implemented Exotel Voicebot bidirectional WebSocket media bridge (`backend/app/voice/exotel_stream.py`) connecting 16-bit PCM streams to `STTService`, `ConversationManager`, and `TTSService`.
- Added `/api/v1/telephony/exotel/*`, `/api/v1/clinics/{clinic_id}/calls*`, and `/api/v1/clinics/{clinic_id}/telephony/settings` routes (`backend/app/api/routes/telephony.py`).
- Added React Call History UI (`frontend/src/components/CallHistoryPanel.tsx`).

## [0.7.0] - Phase 7: Scheduling & Notifications
### Added
- Added PostgreSQL migrations `001_notifications.sql` and `002_notification_template_lang.sql` plus idempotent runner `backend/app/db/migrate.py` (applied to Supabase PostgreSQL).
- Added `NotificationRecord`, `ClinicNotificationSettings`, and `ClinicNotificationSettingsUpdate` schemas (`backend/app/schemas/notification.py`).
- Added `PostgresNotificationRepository` (using `FOR UPDATE SKIP LOCKED` and unique `(appointment_id, notification_type, channel)`) and `InMemoryNotificationRepository` (`backend/app/services/notification_repository.py`).
- Added multilingual notification templates (`backend/app/notifications/templates.py`) and provider abstraction (`NotificationProvider`, `MockNotificationProvider`, `UnconfiguredChannelProvider`) in `backend/app/notifications/providers.py`.
- Implemented `NotificationSchedulerService` (`backend/app/scheduling/notification_scheduler.py`) and `NotificationWorker` (`backend/app/jobs/notification_worker.py`) with bounded exponential backoff and crash recovery.
- Integrated `NotificationSchedulerService` into `BookingService` and wired `NotificationWorker` into FastAPI `lifespan`.
- Added `/api/v1/clinics/{clinic_id}/notifications*` and `/notification-settings` routes (`backend/app/api/routes/notifications.py`) and React Notifications UI (`frontend/src/components/NotificationsPanel.tsx`).

## [0.6.0] - Phase 6: Patient Management System
### Added
- Added Indian/E.164 phone normalization and masking utilities in `backend/app/utils/phone.py`.
- Added clinic-scoped patient schemas (`PatientRecord`, `PatientCreateRequest`, `PatientUpdateRequest`, `PatientSearchResult`, `PatientRegistrationResponse`, `PatientAppointmentsResponse`) in `backend/app/schemas/patient.py`.
- Added `InMemoryPatientRepository` (`backend/app/services/patient_repository.py`) with per-clinic phone uniqueness and `PatientService` (`backend/app/services/patient_service.py`) with identity-verification gating.
- Extended Phase 5 appointments (`AppointmentCreateRequest`, `AppointmentRecord`, `AppointmentRepository`, `BookingService`) with optional `patient_id` linking while preserving backward compatibility.
- Added `register_patient`, `search_patient`, `get_patient_profile`, `update_patient`, and `get_patient_appointments` tools and Phase 6 intents in `backend/app/conversation/`.
- Added `/api/v1/clinics/{clinic_id}/patients*` routes (`backend/app/api/routes/patients.py`) and React Patient Management UI (`frontend/src/components/PatientManagerPanel.tsx`).
- Added `DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` optional config fields and `is_database_configured` check in `backend/app/core/config.py`.

## [0.5.0] - Phase 5: Doctor Availability & Appointment Booking
### Added
- Extended `ClinicDoctorItem` and `ClinicConfig` (`backend/app/schemas/clinic.py`) with configurable working days/hours, breaks, slot duration, blocked dates, and clinic timezone (`Asia/Kolkata` default).
- Added appointment schemas (`AppointmentRecord`, `AppointmentCreateRequest`, `DoctorAvailabilityResponse`, `AvailabilitySlot`) in `backend/app/schemas/appointment.py`.
- Added `InMemoryAppointmentRepository` (`backend/app/services/appointment_repository.py`) with `threading.Lock` atomic check-and-insert to prevent double booking.
- Implemented `AvailabilityService` (`backend/app/services/availability_service.py`) and `BookingService` (`backend/app/services/booking_service.py`).
- Integrated tenant-locked `check_doctors`, `check_availability`, and `book_appointment` tools into `ToolRegistry` and `ConversationManager`.
- Added `/api/v1/clinics/{clinic_id}/doctors/{doctor_id}/availability` and `/api/v1/clinics/{clinic_id}/appointments` endpoints (`backend/app/api/routes/appointments.py`).
- Added React appointment tester UI (`frontend/src/components/AppointmentTesterPanel.tsx`).

## [0.4.0] - Phase 4: Clinic Knowledge Base & Receptionist Personality
### Added
- Added multi-clinic configuration schemas (`ClinicConfig`, `OperatingHoursEntry`, `ClinicServiceItem`, `ClinicDoctorItem`, `ReceptionistPersonalityConfig`) in `backend/app/schemas/clinic.py`.
- Added clinic-isolated `InMemoryClinicRepository` (`backend/app/services/clinic_repository.py`) and `ClinicNotFoundError` (`backend/app/core/exceptions.py`).
- Added deterministic, LLM-independent `ClinicKnowledgeService` (`backend/app/services/clinic_knowledge_service.py`) returning only relevant verified clinic facts and flagging missing fields.
- Added `build_grounded_clinic_prompt()` in `backend/app/conversation/prompt.py` and integrated `ClinicKnowledgeService` into `ConversationManager`.
- Added `/api/v1/clinics/{clinic_id}/{profile,services,doctors,knowledge,knowledge/query,config}` endpoints in `backend/app/api/routes/clinics.py`.
- Added development Clinic Config UI (`frontend/src/components/ClinicConfigPanel.tsx`, `frontend/src/services/clinicApi.ts`, `frontend/src/types/clinic.ts`).
- Updated default `LLM_MODEL` to `gemini-3.5-flash-lite` per Google Gemini API availability.

## [0.3.0] - Phase 3: LLM Integration & Intelligent Conversation Engine
### Added
- Added provider-agnostic `LLMProvider`, `LLMMessage`, `LLMToolDefinition`, `LLMToolCall`, and `LLMResponse` in `backend/app/integrations/llm/base.py`.
- Implemented Google Gemini (`gemini-2.5-flash`) REST adapter in `backend/app/integrations/llm/gemini_client.py` with `x-goog-api-key` header auth, timeouts, and structured error mapping.
- Implemented Clinic AI Receptionist prompt builder (`backend/app/conversation/prompt.py`), 13-class `ReceptionistIntent` classifier (`backend/app/conversation/intents.py`), allowlisted `ToolRegistry` (`backend/app/conversation/tools.py`), clinic/session-isolated `InMemoryConversationStore` (`backend/app/conversation/memory.py`), and `ConversationManager` (`backend/app/conversation/manager.py`).
- Added `POST /api/v1/conversation/message`, `POST /api/v1/conversation/reset`, and `GET /api/v1/conversation/health`.
- Added unit and integration tests for Gemini adapter, conversation engine, medical safety, emergency escalation, tool validation, and Phase 2 STT->Conversation->TTS bridge.

## [0.2.0] - Phase 2: Complete Voice Engine (Sarvam Saaras v4 STT + Fish Audio TTS)
### Added
- Added provider-agnostic `STTProvider` protocol and `STTResult` in `backend/app/voice/stt_base.py`, plus `health_check()` on `TTSProvider`.
- Implemented `SarvamSTTClient` (`backend/app/integrations/stt/sarvam_client.py`) targeting `POST https://api.sarvam.ai/speech-to-text` (`saaras:v4`) and isolated realtime WebSocket config (`backend/app/integrations/stt/sarvam_streaming.py`).
- Implemented `STTService` (`backend/app/services/stt_service.py`) with audio format/size validation and Tamil (`ta-IN`/`transcribe`), Tanglish (`ta-IN`/`codemix`), and English (`en-IN`/`transcribe`) mapping.
- Added `STTResponse` schema and protected, size-limited `POST /api/v1/voice/stt` endpoint.
- Added `python-multipart` dependency for audio file uploads.
- Added comprehensive STT, TTS, and provider-independence unit/integration tests.
- Added domain exception hierarchy in `backend/app/core/exceptions.py` (`ConfigurationError`, `InputValidationError`, `TTSAuthenticationError`, `TTSRateLimitError`, `TTSTimeoutError`, `TTSUnavailableError`).
- Added provider-agnostic `TTSProvider` protocol and `TTSResult` model in `backend/app/voice/tts_base.py`.
- Implemented `FishAudioTTSClient` in `backend/app/integrations/fish_audio/client.py` targeting Fish Audio `POST /v1/tts` with `SecretStr` authentication, configurable model/voice/format/sample rate, timeouts, and error mapping.
- Implemented reusable `TTSService` in `backend/app/services/tts_service.py` with text and language (`ta`, `ta-en`, `en`) validation.
- Added token authentication and sliding-window rate limiting in `backend/app/auth/tts_guard.py`.
- Added `TTSRequest` schema (`backend/app/schemas/voice.py`) and `POST /api/v1/voice/tts` route (`backend/app/api/routes/voice.py`).
- Added unit and integration tests in `backend/tests/unit/test_fish_audio_client.py`, `backend/tests/unit/test_tts_service.py`, and `backend/tests/integration/test_voice_tts.py`.

## [0.1.0] - Phase 1: Project Foundation
### Added
- Established modular `backend/` and `frontend/` directory structure for the Clinic AI Receptionist.
- Set up Python 3.13 virtual environment (`backend/.venv`) with FastAPI, Uvicorn, Pydantic, Pydantic Settings, Python-dotenv, tzdata, Pytest, and HTTPX.
- Implemented centralized `Settings` in `backend/app/core/config.py` with `Asia/Kolkata` timezone validation and `ta-en` default language.
- Implemented structured logging (`text` and `json` formatters) in `backend/app/core/logging.py`.
- Implemented FastAPI application factory in `backend/app/main.py` with graceful lifespan hooks, CORS, and `X-Request-ID` middleware.
- Implemented `GET /health` and `GET /api/v1/health` endpoints with `HealthResponse` schema.
- Scaffolded React + TypeScript + Tailwind CSS frontend skeleton in `frontend/`.
- Added unit and integration tests in `backend/tests/`.
- Added `.env.example`, `.gitignore`, `README.md`, `ARCHITECTURE.md`, `DEVELOPMENT_PLAN.md`, and `CHANGELOG.md`.

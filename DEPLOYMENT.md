# Production Deployment, Security & Operations Guide

## 1. Recommended Production Architecture

- **Frontend (React + Vite + Nginx)**: **Cloudflare Pages** or **Vercel** (static CDN + automatic HTTPS + SPA fallback) or containerized Nginx (`frontend/Dockerfile`).
- **Backend API (FastAPI + Uvicorn)**: **Render Web Service (Starter)** or **Fly.io** (always-on container, native `wss://` WebSocket support for Exotel Voicebot bidirectional audio streaming, automatic TLS/HTTPS, no cold-start timeouts).
- **Background Notification Worker (`python -m app.jobs.run_worker`)**: Dedicated **Render Background Worker** or **Fly.io worker process group** running independently of the API service with `ENABLE_IN_PROCESS_WORKER=false` set on the API service. Uses `PostgreSQL FOR UPDATE SKIP LOCKED` in `PostgresNotificationRepository` to guarantee safe job claiming and zero duplicate processing.
- **Database**: **Supabase PostgreSQL** (managed PostgreSQL with RLS enabled on `notifications`, `clinic_notification_settings`, `call_sessions`, and `clinic_telephony_settings`).
- **External AI & Telephony**:
  - Sarvam AI (`saaras:v4` STT)
  - Google Gemini (`gemini-3.5-flash-lite` LLM)
  - Fish Audio (`s2.1-pro` TTS)
  - Exotel (`api.exotel.com`, Singapore cluster `ns6b11`, HTTPS webhooks + Voicebot `wss://` WebSocket stream)

### Why Not Serverless Functions (e.g. AWS Lambda / Vercel Functions)?
Exotel Voicebot real-time audio streaming requires long-lived bidirectional WebSocket (`wss://`) connections, and `NotificationWorker` requires a persistent polling loop. Serverless HTTP functions terminate WebSockets and background loops.

### Estimated Monthly Infrastructure Cost (Baseline Starter Production)
- **Supabase**: Free tier (\$0/mo) for initial staging/low volume; **Pro (\$25/mo)** recommended for production daily automated backups and PITR.
- **Backend API (always-on 512MB–1GB RAM, WebSocket-capable)**: **\$7/mo** (Render Starter) or **~\$5–\$10/mo** (Fly.io).
- **Dedicated Notification Worker (512MB RAM)**: **\$7/mo** (Render Background Worker) or **~\$3–\$5/mo** (Fly.io).
- **Frontend Static Hosting (Cloudflare Pages / Vercel)**: **\$0/mo** on starter/hobby tiers (or **\$20/mo** Pro for commercial teams).
- **External Usage-Based APIs**: Sarvam AI, Gemini, Fish Audio, and Exotel call/SMS minutes are billed per usage.
- **Total Fixed Hosting Estimate**: **~\$14/mo** (with Supabase Free for staging) to **~\$39/mo** (with Supabase Pro backups for production), excluding variable AI/telephony usage.

---

## 2. Database Backup & Recovery Procedure (Supabase PostgreSQL)

1. **Before Any Migration**:
   - Confirm a recent Supabase automated backup exists (or trigger a manual `pg_dump` snapshot):
     ```bash
     pg_dump "$DATABASE_URL" --format=custom --no-owner --no-acl -f backup_pre_migration_$(date +%Y%m%d_%H%M%S).dump
     ```
2. **Applying Migrations**:
   - Never run destructive `DROP`/`TRUNCATE` commands against production.
   - Apply incremental SQL files in `backend/app/db/migrations/` (`001_notifications.sql`, `002_notification_template_lang.sql`, `003_telephony.sql`) in order.
3. **Recovery**:
   - Restore from Supabase Dashboard (Point-in-Time Recovery / Daily Backup) or `pg_restore --clean --if-exists -d "$DATABASE_URL" backup_file.dump` onto a staging database first to verify integrity before promoting.
4. **Connection Pooling**:
   - Use Supabase's Supavisor transaction/session pooler connection string for high-concurrency API deployments, and keep `connect_timeout=3..5s` on health checks.

---

## 3. Exotel Real-Time Voice Checklist

- `EXOTEL_WEBHOOK_BASE_URL` must be set to the deployed backend's public `https://` URL (no trailing slash).
- `EXOTEL_WEBHOOK_SECRET` must be configured in the hosting secret manager and passed as `?token=...` or `X-Exotel-Webhook-Secret` header in Exotel Applet webhook URLs.
- Exotel Voicebot Applet must point to `wss://<your-backend-domain>/api/v1/telephony/exotel/stream?clinic_id=<clinic_id>` (using TLS `wss://`, not `ws://`). Authenticate via HTTP Basic Auth (`wss://EXOTEL_API_KEY:EXOTEL_API_TOKEN@...`), `X-Exotel-Webhook-Secret` header, or `?token=EXOTEL_WEBHOOK_SECRET`. Audio is streamed as 16-bit mono PCM (`pcm`) at 8000 Hz by default (or `?sample-rate=16000`).
- Never treat an HTTP status webhook (`/inbound`, `/status`) as bidirectional audio streaming.

---

## 4. Monitoring, Logging & Troubleshooting Guide

- **Liveness**: `GET /health` -> `200 OK` (`{"status": "ok"}`).
- **Readiness**: `GET /health/ready` -> `200 OK` (`database: "connected"`) or `503 Service Unavailable` (`database: "unavailable"`).
- **Structured Logs**: Set `LOG_FORMAT=json` and `LOG_LEVEL=INFO` in production. Every response includes `X-Request-ID` for log correlation.
- **Troubleshooting**:
  - `503` on `/health/ready`: Verify `DATABASE_URL`, Supabase project status, and outbound port `5432`/`6543` firewall rules.
  - `401` on Dashboard APIs: Verify `AUTH_SECRET_KEY` matches the key used to mint the staff Bearer token and check token expiration (`exp`).
  - `403` on Clinic routes: Staff token's `clinic_ids` claim does not include the requested `clinic_id` or role is insufficient (`owner` > `admin` > `receptionist`).
  - Notifications stuck in `PENDING`: Confirm the dedicated `worker` service is running (`python -m app.jobs.run_worker`) and check `notification_worker` logs.

---

## 5. Staged Deployment Checklist

- **Stage A — Local Production Verification**:
  - `docker compose build` and `docker compose up -d`
  - Verify `http://localhost:8000/health/ready` and `http://localhost:8080`
  - Run `pytest` inside `backend/.venv`
- **Stage B — Staging Deployment**:
  - Deploy frontend and backend + worker to staging with `ENVIRONMENT=staging`, staging `CORS_ORIGINS`, and staging `EXOTEL_WEBHOOK_BASE_URL`.
  - Verify auth (`401`/`403`), DB persistence, AI providers, and worker recovery.
- **Stage C — Production Deployment (Requires Explicit User Approval)**:
  - Confirm Supabase backup, production secrets in host secret manager, `ENVIRONMENT=production`, HTTPS domain, non-localhost `CORS_ORIGINS`, and Exotel Voicebot Applet `wss://` URL.

# System Architecture — Clinic AI Receptionist

## Architectural Principles

1. **Strict Separation of Concerns**: API routes, authentication/authorization, voice processing, Fish Audio TTS, STT, LLM, conversation management, clinic/appointment/patient services, scheduling, notifications, and database access live in dedicated modules.
2. **Dependency Injection**: Configuration, database sessions, and service instances are injected via FastAPI `Depends`.
3. **Reliability & Atomicity**: Appointment booking will be atomic (preventing double-booking), and scheduled tasks will persist in PostgreSQL with idempotent execution and retry/recovery handling (`Asia/Kolkata` default timezone).
4. **Healthcare Safety & Privacy**: No medical advice, diagnosis, or report interpretation; emergency escalation protocol; minimal data collection; secrets strictly isolated to backend environment variables.

## Directory Structure

```text
voice agent/
├── .env.example
├── .gitignore
├── ARCHITECTURE.md
├── CHANGELOG.md
├── DEVELOPMENT_PLAN.md
├── README.md
├── backend/
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI application factory & lifespan
│   │   ├── api/
│   │   │   ├── dependencies.py      # Shared FastAPI dependencies
│   │   │   ├── routes/
│   │   │   │   └── health.py        # Health-check endpoints
│   │   │   └── websockets/          # Real-time voice WebSockets (future)
│   │   ├── auth/                    # Authentication & RBAC (future)
│   │   ├── core/
│   │   │   ├── config.py            # Centralized Pydantic Settings
│   │   │   └── logging.py           # Structured text/JSON logging
│   │   ├── conversation/            # Conversation state & clinic prompt mgmt (future)
│   │   ├── db/
│   │   │   └── migrations/          # Supabase PostgreSQL migrations (future)
│   │   ├── integrations/
│   │   │   ├── fish_audio/          # Fish Audio TTS adapter (future)
│   │   │   ├── stt/                 # Configurable STT adapter (future)
│   │   │   ├── llm/                 # Replaceable LLM adapter (future)
│   │   │   └── telephony/           # Telephony adapter (future)
│   │   ├── jobs/                    # Idempotent background jobs (future)
│   │   ├── models/                  # ORM models (future)
│   │   ├── notifications/           # Confirmation & reminder delivery (future)
│   │   ├── scheduling/              # Persistent APScheduler engine (future)
│   │   ├── schemas/
│   │   │   └── health.py            # Health-check response schema
│   │   ├── services/                # Clinic, appointment, patient services (future)
│   │   ├── utils/                   # Shared utilities
│   │   └── voice/                   # Modular audio processing layer (future)
│   └── tests/
│       ├── unit/                    # Unit tests
│       └── integration/             # API & integration tests
└── frontend/
    ├── index.html
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    └── src/
        ├── App.tsx
        ├── main.tsx
        ├── index.css
        ├── components/              # Reusable UI components
        ├── pages/                   # Application pages
        ├── services/                # API/WebSocket clients
        ├── hooks/                   # Custom React hooks
        ├── types/                   # TypeScript interfaces
        └── utils/                   # Frontend utilities
```

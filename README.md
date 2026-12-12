# Clinic AI Receptionist

A production-oriented Clinic AI Receptionist platform for multi-speciality clinics, supporting Tamil, Tanglish, and English voice interactions, administrative enquiries, appointment management, reminders, and human staff escalation.

> **Healthcare Safety Boundary**: The AI receptionist is strictly an administrative assistant, not a medical professional. It never diagnoses, prescribes medication, interprets laboratory reports, or provides clinical treatment recommendations.

## Current Status

- **Phase 1 (Project Foundation)**: Complete.
- **Phase 2 (Voice Engine — Sarvam Saaras v4 STT + Fish Audio TTS)**: Complete.
- **Phase 3 (LLM Integration & Conversation Engine)**: Complete.
  - **LLM**: Provider-agnostic `LLMProvider` (`backend/app/integrations/llm/base.py`) with Google Gemini (`gemini-2.5-flash`) adapter (`backend/app/integrations/llm/gemini_client.py`).
  - **Conversation Engine**: `ConversationManager` (`backend/app/conversation/manager.py`), configurable clinic prompt (`prompt.py`), 13-intent classifier (`intents.py`), clinic/session-isolated `InMemoryConversationStore` (`memory.py`), and allowlisted `ToolRegistry` (`tools.py`).
  - **Endpoints**: `POST /api/v1/conversation/message`, `POST /api/v1/conversation/reset`, `GET /api/v1/conversation/health`.

## LLM Setup (Google Gemini)

1. Create an API key in [Google AI Studio](https://aistudio.google.com/).
2. Add to `.env` (backend-only, never expose to frontend):
   ```env
   LLM_PROVIDER=gemini
   LLM_API_KEY=your_gemini_api_key
   LLM_MODEL=gemini-2.5-flash
   LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta
   LLM_TIMEOUT_SECONDS=30.0
   LLM_TEMPERATURE=0.3
   LLM_MAX_OUTPUT_TOKENS=512
   CONVERSATION_MAX_HISTORY_MESSAGES=20
   ```
3. To swap LLM providers later (e.g., Groq or OpenAI-compatible), implement `LLMProvider` in `backend/app/integrations/llm/` and wire it in `backend/app/api/dependencies.py` without modifying `ConversationManager`.

## Prerequisites

- Python 3.11+ (verified with Python 3.13.7)
- Node.js 20+ and npm (verified with Node v24.12.0, npm 11.6.2)
- **Sarvam AI API key** (`SARVAM_API_KEY`) for live STT
- **Fish Audio API key** (`FISH_AUDIO_API_KEY`) for live TTS

## Environment Setup

1. Copy `.env.example` to `.env` at the project root (or `backend/.env`):
   ```powershell
   Copy-Item .env.example .env
   ```

2. Configure credentials and provider settings in `.env` (never commit `.env` or expose keys to the frontend):
   ```env
   # Sarvam AI STT (Saaras v4)
   SARVAM_API_KEY=your_sarvam_api_subscription_key
   SARVAM_STT_MODEL=saaras:v4
   SARVAM_STT_MODE=transcribe
   SARVAM_STT_LANGUAGE_CODE=ta-IN
   SARVAM_STT_TIMEOUT_SECONDS=20.0
   STT_MAX_AUDIO_BYTES=10485760

   # Fish Audio TTS
   FISH_AUDIO_API_KEY=your_fish_audio_api_key
   FISH_AUDIO_MODEL=s2.1-pro
   FISH_AUDIO_VOICE_ID=your_32_char_hex_reference_id
   FISH_AUDIO_OUTPUT_FORMAT=mp3
   FISH_AUDIO_SAMPLE_RATE=44100
   FISH_AUDIO_TIMEOUT_SECONDS=15.0

   # Endpoint Protection (recommended in dev; required in staging/production)
   TTS_API_TOKEN=choose_a_local_bearer_token
   ```

## Starting the Backend

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```
- Health check: `GET http://localhost:8000/health` and `GET http://localhost:8000/api/v1/health`
- API documentation: `http://localhost:8000/docs` and `http://localhost:8000/redoc`

## Testing STT (`POST /api/v1/voice/stt`)

When `SARVAM_API_KEY` is configured, test Tamil (`ta`), Tanglish (`ta-en` -> `codemix`), and English (`en`) audio files (WAV, MP3, OGG, M4A, WebM, etc., up to 10 MB / 30s for REST):

```powershell
# Tanglish (uses mode=codemix)
curl.exe -X POST "http://localhost:8000/api/v1/voice/stt" `
  -H "X-API-Key: choose_a_local_bearer_token" `
  -F "file=@tanglish_sample.wav" `
  -F "language=ta-en"

# Tamil (uses language_code=ta-IN, mode=transcribe)
curl.exe -X POST "http://localhost:8000/api/v1/voice/stt" `
  -H "X-API-Key: choose_a_local_bearer_token" `
  -F "file=@tamil_sample.wav" `
  -F "language=ta"

# English (uses language_code=en-IN, mode=transcribe)
curl.exe -X POST "http://localhost:8000/api/v1/voice/stt" `
  -H "X-API-Key: choose_a_local_bearer_token" `
  -F "file=@english_sample.wav" `
  -F "language=en"
```

## Testing TTS (`POST /api/v1/voice/tts`)

When `FISH_AUDIO_API_KEY` is configured, test all three target languages:

```powershell
# Tamil
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/voice/tts" `
  -Method Post `
  -Headers @{ "Content-Type" = "application/json"; "X-API-Key" = "choose_a_local_bearer_token" } `
  -Body '{"text": "வணக்கம்! எங்கள் மருத்துவமனைக்கு வரவேற்கிறோம். உங்களுக்கு எப்படி உதவலாம்?", "language": "ta"}' `
  -OutFile "test_ta.mp3"

# Tanglish
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/voice/tts" `
  -Method Post `
  -Headers @{ "Content-Type" = "application/json"; "X-API-Key" = "choose_a_local_bearer_token" } `
  -Body '{"text": "Vanakkam! Enga clinic-ku welcome. Ungalukku eppadi help pannalaam?", "language": "ta-en"}' `
  -OutFile "test_tanglish.mp3"

# English
Invoke-RestMethod -Uri "http://localhost:8000/api/v1/voice/tts" `
  -Method Post `
  -Headers @{ "Content-Type" = "application/json"; "X-API-Key" = "choose_a_local_bearer_token" } `
  -Body '{"text": "Hello! Welcome to our clinic. How may I help you today?", "language": "en"}' `
  -OutFile "test_en.mp3"
```

## Known Limitations & Data Retention

- **Tamil / Tanglish Voice Support**: Not every Fish Audio `reference_id` supports Tamil script or natural Tamil-English code-switching. Audition candidate voices before selecting a production `FISH_AUDIO_VOICE_ID`.
- **Sarvam REST Audio Duration**: Sarvam's file-based `POST /speech-to-text` endpoint supports up to 30 seconds per request; longer real-time streams will use the isolated WebSocket adapter (`wss://api.sarvam.ai/speech-to-text-realtime/ws`) in later phases.
- **Data Retention & Privacy**: Uploaded audio and synthesized audio are processed in memory and are **not** persisted to disk or database. Application logs record only metadata (`language`, `mode`, `bytes`, `latency_ms`, `request_id`), never raw patient audio, transcripts, or API keys.

## Common Provider Errors

| Status | Cause | Resolution |
| :--- | :--- | :--- |
| `503` | Missing `SARVAM_API_KEY` or `FISH_AUDIO_API_KEY` | Configure keys in `.env` and restart backend |
| `502` | Provider rejected credentials (`401`/`403`) or returned `5xx` | Verify API key validity and provider status |
| `429` | Local rate limit or provider rate limit exceeded | Wait for `Retry-After` seconds before retrying |
| `504` | Provider request timed out | Check network or increase `*_TIMEOUT_SECONDS` |
| `413` | Audio upload exceeds `STT_MAX_AUDIO_BYTES` | Upload a smaller clip (default max 10 MB) |
| `422` | Empty text/audio or unsupported format/language | Check request payload and audio MIME/extension |

## Running Automated Tests

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```
All automated tests use mocked HTTP transports and do not consume paid API credits.

## Frontend

```powershell
cd frontend
npm run dev      # Development server
npm run build    # Production build verification
```

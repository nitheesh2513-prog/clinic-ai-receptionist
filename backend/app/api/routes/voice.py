"""Voice STT and TTS API routes."""

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status

from app.api.dependencies import get_app_settings, get_stt_service, get_tts_service
from app.auth.tts_guard import verify_tts_access
from app.core.config import Settings
from app.schemas.voice import STTResponse, TTSRequest
from app.services.stt_service import STTService
from app.services.tts_service import TTSService

router = APIRouter(prefix="/voice", tags=["Voice"])


@router.post(
    "/tts",
    summary="Synthesize speech from text",
    dependencies=[Depends(verify_tts_access)],
    responses={
        200: {
            "description": "Generated audio stream",
            "content": {
                "audio/mpeg": {},
                "audio/wav": {},
                "audio/pcm": {},
                "audio/opus": {},
            },
        },
        401: {"description": "Invalid or missing voice API token"},
        403: {"description": "Voice endpoint disabled without token outside development"},
        422: {"description": "Invalid text or language input"},
        429: {"description": "Rate limit exceeded"},
        502: {"description": "TTS provider authentication or availability failure"},
        503: {"description": "Missing Fish Audio configuration"},
        504: {"description": "TTS provider timeout"},
    },
)
async def text_to_speech(
    payload: TTSRequest,
    tts_service: TTSService = Depends(get_tts_service),
) -> Response:
    """Generate speech audio for Tamil, Tanglish, or English text using Fish Audio."""
    result = await tts_service.synthesize_speech(
        text=payload.text,
        language=payload.language,
    )
    return Response(
        content=result.audio_bytes,
        media_type=result.content_type,
        headers={
            "X-TTS-Provider": result.provider,
            "X-TTS-Model": result.model,
            "X-TTS-Format": result.audio_format,
            "X-TTS-Sample-Rate": str(result.sample_rate),
            "X-TTS-Language": result.language,
        },
    )


@router.post(
    "/stt",
    response_model=STTResponse,
    summary="Transcribe speech audio to text",
    dependencies=[Depends(verify_tts_access)],
    responses={
        200: {"description": "Normalized transcription result"},
        401: {"description": "Invalid or missing voice API token"},
        403: {"description": "Voice endpoint disabled without token outside development"},
        413: {"description": "Uploaded audio file exceeds size limit"},
        422: {"description": "Empty or unsupported audio file"},
        429: {"description": "Rate limit exceeded"},
        502: {"description": "STT provider authentication or availability failure"},
        503: {"description": "Missing Sarvam STT configuration"},
        504: {"description": "STT provider timeout"},
    },
)
async def speech_to_text(
    file: UploadFile = File(..., description="Audio file (WAV, MP3, OGG, M4A, WebM, etc.)"),
    language: Literal["ta", "ta-en", "en"] = Form(default="ta-en"),
    mode: Literal["transcribe", "translate", "verbatim", "translit", "codemix"] | None = Form(
        default=None
    ),
    stt_service: STTService = Depends(get_stt_service),
    settings: Settings = Depends(get_app_settings),
) -> STTResponse:
    """Transcribe Tamil, Tanglish, or English speech audio using Sarvam Saaras v4."""
    audio_bytes = await file.read(settings.STT_MAX_AUDIO_BYTES + 1)
    if len(audio_bytes) > settings.STT_MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Audio file exceeds maximum size of {settings.STT_MAX_AUDIO_BYTES} bytes.",
        )

    result = await stt_service.transcribe_audio(
        audio_bytes,
        filename=file.filename or "audio.wav",
        content_type=file.content_type,
        language=language,
        mode=mode,
    )
    return STTResponse(
        text=result.text,
        language_code=result.language_code,
        provider=result.provider,
        model=result.model,
        mode=result.mode,
        request_id=result.request_id,
        latency_ms=result.latency_ms,
    )

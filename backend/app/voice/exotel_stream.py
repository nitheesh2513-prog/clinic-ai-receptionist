"""Exotel Voicebot bidirectional WebSocket media bridge.

Connects Exotel's documented 16-bit linear PCM (8kHz/16kHz) Base64 JSON stream
to the existing Phase 2 STTService, Phase 3-6 ConversationManager, and Phase 2 TTSService.
"""

import base64
import io
import json
import math
import wave
from array import array
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from app.conversation.manager import ConversationManager
from app.core.logging import get_logger
from app.services.stt_service import STTService
from app.services.telephony_service import TelephonyService
from app.services.tts_service import TTSService

_EXOTEL_CHUNK_BYTES = 3200  # 100ms at 16kHz / 200ms at 8kHz; strict multiple of 320 bytes
_SILENCE_RMS_THRESHOLD = 250
_UTTERANCE_END_SILENCE_FRAMES = 5


def _pcm16_rms(chunk: bytes) -> float:
    """Compute RMS amplitude for 16-bit signed little-endian PCM bytes."""
    usable_len = len(chunk) - (len(chunk) % 2)
    if usable_len <= 0:
        return 0.0
    samples = array("h")
    samples.frombytes(chunk[:usable_len])
    total = sum(s * s for s in samples)
    return math.sqrt(total / len(samples))


def pcm_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 8000) -> bytes:
    """Wrap raw 16-bit mono little-endian PCM bytes in a WAV container for STT."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def chunk_pcm_for_exotel(pcm_bytes: bytes, chunk_size: int = _EXOTEL_CHUNK_BYTES) -> list[str]:
    """Split PCM bytes into 320-byte-aligned Base64 chunks for Exotel media frames."""
    if not pcm_bytes:
        return []
    aligned_chunk = max(320, (chunk_size // 320) * 320)
    remainder = len(pcm_bytes) % 320
    if remainder:
        pcm_bytes = pcm_bytes + (b"\x00" * (320 - remainder))

    return [
        base64.b64encode(pcm_bytes[i : i + aligned_chunk]).decode("ascii")
        for i in range(0, len(pcm_bytes), aligned_chunk)
    ]


class ExotelMediaBridge:
    """Handles a single Exotel Voicebot WebSocket call stream."""

    def __init__(
        self,
        *,
        stt_service: STTService,
        conversation_manager: ConversationManager,
        tts_service: TTSService,
        telephony_service: TelephonyService,
    ) -> None:
        self._stt = stt_service
        self._conversation = conversation_manager
        self._tts = tts_service
        self._telephony = telephony_service
        self._logger = get_logger("app.voice.exotel_stream")

    async def _send_audio_response(
        self,
        websocket: WebSocket,
        stream_sid: str,
        text: str,
        language: str,
        sample_rate: int = 8000,
    ) -> None:
        """Synthesize text via Fish Audio TTS (16-bit PCM) and stream Exotel media frames."""
        try:
            tts_res = await self._tts.synthesize_speech(
                text,
                language=language,
                output_format="pcm",
                sample_rate=sample_rate,
            )
            for b64_chunk in chunk_pcm_for_exotel(tts_res.audio_bytes):
                await websocket.send_text(
                    json.dumps(
                        {
                            "event": "media",
                            "stream_sid": stream_sid,
                            "media": {"payload": b64_chunk},
                        }
                    )
                )
            await websocket.send_text(
                json.dumps(
                    {
                        "event": "mark",
                        "stream_sid": stream_sid,
                        "mark": {"name": "turn-end"},
                    }
                )
            )
        except Exception as exc:
            self._logger.error("TTS playback failed on stream %s: %s", stream_sid, exc.__class__.__name__)
            await websocket.send_text(
                json.dumps(
                    {
                        "event": "mark",
                        "stream_sid": stream_sid,
                        "mark": {"name": "tts-fallback"},
                    }
                )
            )

    async def process_utterance(
        self,
        *,
        clinic_id: str,
        session_id: str,
        pcm_bytes: bytes,
        sample_rate: int = 8000,
    ) -> tuple[str, str]:
        """Run STT -> ConversationManager -> reply text with safe fallback."""
        wav_bytes = pcm_to_wav_bytes(pcm_bytes, sample_rate=sample_rate)
        try:
            stt_res = await self._stt.transcribe_audio(
                wav_bytes,
                filename="exotel_utterance.wav",
                content_type="audio/wav",
            )
        except Exception as exc:
            self._logger.warning("STT failed during call (session=%s): %s", session_id, exc.__class__.__name__)
            return "Sorry, I could not hear you clearly. Could you please repeat that?", "en"

        if not stt_res.text.strip():
            return "I didn't catch that. Could you please repeat?", "en"

        try:
            conv_res = await self._conversation.handle_message(
                clinic_id=clinic_id,
                session_id=session_id,
                message=stt_res.text,
            )
            return conv_res.reply_text, conv_res.language
        except Exception as exc:
            self._logger.error(
                "ConversationManager failed during call (clinic=%s, session=%s): %s",
                clinic_id,
                session_id,
                exc.__class__.__name__,
            )
            return (
                "I'm having trouble processing that right now. Let me connect you with our clinic staff or arrange a callback.",
                "en",
            )

    async def handle_websocket(self, websocket: WebSocket) -> None:
        """Accept and process an Exotel Voicebot WebSocket session."""
        await websocket.accept()
        stream_sid = ""
        call_sid = ""
        clinic_id = websocket.query_params.get("clinic_id", "default-clinic")
        session_id = websocket.query_params.get("session_id", f"ws_{id(websocket)}")
        raw_rate = websocket.query_params.get("sample-rate", "8000")
        sample_rate = int(raw_rate) if raw_rate in ("8000", "16000", "24000") else 8000
        audio_buffer = bytearray()
        silence_frames = 0
        speech_detected = False

        try:
            while True:
                raw_msg = await websocket.receive_text()
                try:
                    event_data: dict[str, Any] = json.loads(raw_msg)
                except ValueError:
                    continue

                event = event_data.get("event")
                if event == "connected":
                    continue

                if event == "start":
                    start_obj = event_data.get("start") or {}
                    stream_sid = str(event_data.get("stream_sid") or start_obj.get("stream_sid") or "")
                    call_sid = str(start_obj.get("call_sid") or "")
                    media_fmt = start_obj.get("media_format") or {}
                    if isinstance(media_fmt.get("sample_rate"), int):
                        sample_rate = media_fmt["sample_rate"]

                    custom = start_obj.get("custom_parameters") or {}
                    clinic_id = str(custom.get("clinic_id") or clinic_id)
                    session_id = str(custom.get("session_id") or session_id)
                    from_num = str(start_obj.get("from") or "")
                    to_num = str(start_obj.get("to") or "")
                    greeting_text = (
                        "Vanakkam! Welcome to the clinic. I am your AI receptionist. How may I help you today?"
                    )
                    if call_sid and to_num:
                        try:
                            inbound = self._telephony.handle_inbound_webhook(
                                exotel_call_sid=call_sid,
                                from_number=from_num or "unknown",
                                to_number=to_num,
                            )
                            clinic_id = inbound.clinic_id
                            session_id = inbound.session_id
                            greeting_text = inbound.greeting_text
                        except Exception as exc:
                            self._logger.warning(
                                "Stream start session lookup failed (call_sid=%s): %s",
                                call_sid,
                                exc.__class__.__name__,
                            )

                    await self._send_audio_response(
                        websocket,
                        stream_sid,
                        greeting_text,
                        "ta-en",
                        sample_rate=sample_rate,
                    )

                elif event == "clear":
                    # Caller barged in: discard buffered partial utterance
                    audio_buffer.clear()
                    silence_frames = 0
                    speech_detected = False
                    continue

                elif event in ("dtmf", "mark"):
                    continue

                elif event == "media":
                    media = event_data.get("media") or {}
                    payload_b64 = media.get("payload")
                    if not isinstance(payload_b64, str) or not payload_b64:
                        continue
                    try:
                        chunk = base64.b64decode(payload_b64)
                    except ValueError:
                        continue

                    audio_buffer.extend(chunk)
                    rms = _pcm16_rms(chunk)

                    if rms >= _SILENCE_RMS_THRESHOLD:
                        speech_detected = True
                        silence_frames = 0
                    elif speech_detected:
                        silence_frames += 1

                    if speech_detected and silence_frames >= _UTTERANCE_END_SILENCE_FRAMES:
                        utterance = bytes(audio_buffer)
                        audio_buffer.clear()
                        silence_frames = 0
                        speech_detected = False

                        await websocket.send_text(
                            json.dumps({"event": "clear", "stream_sid": stream_sid})
                        )
                        reply_text, lang = await self.process_utterance(
                            clinic_id=clinic_id,
                            session_id=session_id,
                            pcm_bytes=utterance,
                            sample_rate=sample_rate,
                        )
                        await self._send_audio_response(
                            websocket,
                            stream_sid,
                            reply_text,
                            lang,
                            sample_rate=sample_rate,
                        )

                elif event == "stop":
                    if call_sid:
                        self._telephony.handle_status_callback(
                            exotel_call_sid=call_sid,
                            raw_status="completed",
                        )
                    break

        except WebSocketDisconnect:
            if call_sid:
                self._telephony.handle_status_callback(
                    exotel_call_sid=call_sid,
                    raw_status="completed",
                )

"""Isolated Sarvam AI Saaras v4 Realtime WebSocket streaming adapter.

Kept separate from file-based REST transcription (`sarvam_client.py`) and not
wired to telephony until Phase 8.
"""

from urllib.parse import urlencode

from app.core.config import Settings
from app.core.exceptions import ConfigurationError


class SarvamRealtimeSTTConfig:
    """Builds connection parameters for Sarvam realtime STT WebSocket."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def build_ws_url(
        self,
        *,
        language_code: str = "auto",
        mode: str = "transcribe",
        sample_rate: int = 16000,
    ) -> str:
        """Return the documented wss://api.sarvam.ai/speech-to-text-realtime/ws URL."""
        base_ws = (
            self._settings.SARVAM_BASE_URL.rstrip("/")
            .replace("https://", "wss://")
            .replace("http://", "ws://")
        )
        query = urlencode(
            {
                "model": self._settings.SARVAM_STT_MODEL,
                "mode": mode,
                "language-code": language_code,
                "sample_rate": str(sample_rate),
            }
        )
        return f"{base_ws}/speech-to-text-realtime/ws?{query}"

    def build_headers(self) -> dict[str, str]:
        """Return authentication headers for WebSocket handshake."""
        if not self._settings.SARVAM_API_KEY:
            raise ConfigurationError("SARVAM_API_KEY is not configured.")
        api_key = self._settings.SARVAM_API_KEY.get_secret_value().strip()
        if not api_key:
            raise ConfigurationError("SARVAM_API_KEY cannot be empty.")
        return {"api-subscription-key": api_key}

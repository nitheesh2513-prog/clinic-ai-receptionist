"""Centralized application configuration using Pydantic Settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_DIR = Path(__file__).resolve().parents[3]
_BACKEND_DIR = Path(__file__).resolve().parents[2]

_VALID_SAMPLE_RATES: dict[str, set[int]] = {
    "mp3": {32000, 44100},
    "wav": {8000, 16000, 24000, 32000, 44100},
    "pcm": {8000, 16000, 24000, 32000, 44100},
    "opus": {48000},
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env files."""

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_DIR / ".env"), str(_BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_NAME: str = "Clinic AI Receptionist"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Logging
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    LOG_FORMAT: Literal["json", "text"] = "text"

    # Clinic & Localization
    BUSINESS_TIMEZONE: str = "Asia/Kolkata"
    DEFAULT_LANGUAGE: Literal["ta", "ta-en", "en"] = "ta-en"
    SUPPORTED_LANGUAGES: list[str] = ["ta", "ta-en", "en"]

    # CORS
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # Fish Audio TTS
    FISH_AUDIO_API_KEY: SecretStr | None = None
    FISH_AUDIO_BASE_URL: str = "https://api.fish.audio"
    FISH_AUDIO_MODEL: str = "s2.1-pro"
    FISH_AUDIO_VOICE_ID: str | None = None
    FISH_AUDIO_OUTPUT_FORMAT: Literal["mp3", "wav", "pcm", "opus"] = "mp3"
    FISH_AUDIO_SAMPLE_RATE: int = 44100
    FISH_AUDIO_TIMEOUT_SECONDS: float = 15.0

    # Sarvam AI STT (Saaras v4)
    SARVAM_API_KEY: SecretStr | None = None
    SARVAM_BASE_URL: str = "https://api.sarvam.ai"
    SARVAM_STT_MODEL: str = "saaras:v4"
    SARVAM_STT_MODE: Literal["transcribe", "translate", "verbatim", "translit", "codemix"] = "transcribe"
    SARVAM_STT_LANGUAGE_CODE: str = "ta-IN"
    SARVAM_STT_TIMEOUT_SECONDS: float = 20.0
    STT_MAX_AUDIO_BYTES: int = 10 * 1024 * 1024

    # Voice & Dashboard Security
    TTS_API_TOKEN: SecretStr | None = None
    AUTH_SECRET_KEY: SecretStr | None = None
    TTS_RATE_LIMIT_REQUESTS: int = 20
    TTS_RATE_LIMIT_WINDOW_SECONDS: int = 60

    # LLM Provider Configuration
    LLM_PROVIDER: Literal["gemini"] = "gemini"
    LLM_API_KEY: SecretStr | None = None
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    LLM_TIMEOUT_SECONDS: float = 30.0
    LLM_TEMPERATURE: float = 0.3
    LLM_MAX_OUTPUT_TOKENS: int = 512

    # Conversation Engine
    CONVERSATION_MAX_HISTORY_MESSAGES: int = 20
    CONVERSATION_MAX_MESSAGE_LENGTH: int = 2000

    # Notification Worker
    ENABLE_IN_PROCESS_WORKER: bool = True
    NOTIFICATION_WORKER_POLL_SECONDS: float = 5.0

    # Database / Supabase (optional until database phase is enabled)
    DATABASE_URL: SecretStr | None = None
    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: SecretStr | None = None

    # Exotel Telephony (never expose in frontend or commit real keys)
    EXOTEL_ACCOUNT_SID: str | None = None
    EXOTEL_API_KEY: SecretStr | None = None
    EXOTEL_API_TOKEN: SecretStr | None = None
    EXOTEL_SUBDOMAIN: str = "api.in.exotel.com"
    EXOTEL_PHONE_NUMBER: str | None = None
    EXOTEL_WEBHOOK_BASE_URL: str | None = None
    EXOTEL_WEBHOOK_SECRET: SecretStr | None = None
    EXOTEL_TIMEOUT_SECONDS: float = 15.0
    TELEPHONY_OUTBOUND_RATE_LIMIT_PER_MINUTE: int = 10

    @property
    def is_database_configured(self) -> bool:
        """Return True if PostgreSQL or Supabase backend credentials are configured."""
        has_db_url = bool(self.DATABASE_URL and self.DATABASE_URL.get_secret_value().strip())
        has_supabase = bool(
            self.SUPABASE_URL
            and self.SUPABASE_URL.strip()
            and self.SUPABASE_SERVICE_ROLE_KEY
            and self.SUPABASE_SERVICE_ROLE_KEY.get_secret_value().strip()
        )
        return has_db_url or has_supabase

    @field_validator("BUSINESS_TIMEZONE")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        """Ensure the configured timezone is a valid IANA timezone."""
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Invalid IANA timezone: '{value}'") from exc
        return value

    @field_validator("FISH_AUDIO_TIMEOUT_SECONDS", "SARVAM_STT_TIMEOUT_SECONDS", "LLM_TIMEOUT_SECONDS")
    @classmethod
    def validate_timeout(cls, value: float) -> float:
        """Ensure provider request timeouts are positive."""
        if value <= 0:
            raise ValueError("Provider timeout must be greater than 0")
        return value

    @field_validator("CONVERSATION_MAX_HISTORY_MESSAGES", "CONVERSATION_MAX_MESSAGE_LENGTH", "LLM_MAX_OUTPUT_TOKENS")
    @classmethod
    def validate_positive_int(cls, value: int) -> int:
        """Ensure conversation and LLM token limits are positive integers."""
        if value <= 0:
            raise ValueError("Limit must be greater than 0")
        return value

    @field_validator("STT_MAX_AUDIO_BYTES")
    @classmethod
    def validate_max_audio_bytes(cls, value: int) -> int:
        """Ensure STT max audio upload size is positive."""
        if value <= 0:
            raise ValueError("STT_MAX_AUDIO_BYTES must be greater than 0")
        return value

    @model_validator(mode="after")
    def validate_fish_audio_audio_settings(self) -> "Settings":
        """Validate sample rate compatibility with the selected audio format."""
        allowed = _VALID_SAMPLE_RATES[self.FISH_AUDIO_OUTPUT_FORMAT]
        if self.FISH_AUDIO_SAMPLE_RATE not in allowed:
            allowed_str = ", ".join(str(r) for r in sorted(allowed))
            raise ValueError(
                f"Sample rate {self.FISH_AUDIO_SAMPLE_RATE} is not supported for format "
                f"'{self.FISH_AUDIO_OUTPUT_FORMAT}'. Supported values: {allowed_str}"
            )
        return self

    def validate_production_settings(self) -> None:
        """Fail fast on missing or unsafe configuration when ENVIRONMENT=='production'."""
        if self.ENVIRONMENT != "production":
            return
        errors: list[str] = []
        if not (self.AUTH_SECRET_KEY and self.AUTH_SECRET_KEY.get_secret_value().strip()):
            errors.append("AUTH_SECRET_KEY must be set in production")
        if not (self.DATABASE_URL and self.DATABASE_URL.get_secret_value().strip()):
            errors.append("DATABASE_URL must be set in production")
        if not self.CORS_ORIGINS or all(
            "localhost" in origin or "127.0.0.1" in origin for origin in self.CORS_ORIGINS
        ):
            errors.append("CORS_ORIGINS must include non-localhost production origins")
        if self.DEBUG:
            errors.append("DEBUG must be False in production")
        if errors:
            raise ValueError("Invalid production configuration: " + "; ".join(errors))


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()

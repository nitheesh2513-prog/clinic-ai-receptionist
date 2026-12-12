"""Unit tests for application configuration."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_default_settings() -> None:
    """Verify default configuration values."""
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "Clinic AI Receptionist"
    assert settings.APP_VERSION == "0.1.0"
    assert settings.ENVIRONMENT == "development"
    assert settings.BUSINESS_TIMEZONE == "Asia/Kolkata"
    assert settings.DEFAULT_LANGUAGE == "ta-en"
    assert settings.LOG_LEVEL == "INFO"


def test_valid_custom_timezone() -> None:
    """Verify valid IANA timezones are accepted."""
    settings = Settings(_env_file=None, BUSINESS_TIMEZONE="UTC")
    assert settings.BUSINESS_TIMEZONE == "UTC"


def test_invalid_timezone_raises_validation_error() -> None:
    """Verify invalid IANA timezones fail fast at startup."""
    with pytest.raises(ValidationError, match="Invalid IANA timezone"):
        Settings(_env_file=None, BUSINESS_TIMEZONE="Invalid/Timezone")


def test_fish_audio_defaults_and_secret_masking() -> None:
    """Verify Fish Audio default settings and SecretStr masking."""
    settings = Settings(_env_file=None, FISH_AUDIO_API_KEY="super-secret-key")
    assert settings.FISH_AUDIO_MODEL == "s2.1-pro"
    assert settings.FISH_AUDIO_OUTPUT_FORMAT == "mp3"
    assert settings.FISH_AUDIO_SAMPLE_RATE == 44100
    assert "super-secret-key" not in repr(settings)
    assert "super-secret-key" not in str(settings.FISH_AUDIO_API_KEY)


def test_invalid_sample_rate_for_format_raises_validation_error() -> None:
    """Verify incompatible format and sample_rate combinations fail validation."""
    with pytest.raises(ValidationError, match="not supported for format"):
        Settings(_env_file=None, FISH_AUDIO_OUTPUT_FORMAT="mp3", FISH_AUDIO_SAMPLE_RATE=16000)

    with pytest.raises(ValidationError, match="not supported for format"):
        Settings(_env_file=None, FISH_AUDIO_OUTPUT_FORMAT="opus", FISH_AUDIO_SAMPLE_RATE=44100)


def test_non_positive_timeout_raises_validation_error() -> None:
    """Verify FISH_AUDIO_TIMEOUT_SECONDS must be positive."""
    with pytest.raises(ValidationError, match="greater than 0"):
        Settings(_env_file=None, FISH_AUDIO_TIMEOUT_SECONDS=0)

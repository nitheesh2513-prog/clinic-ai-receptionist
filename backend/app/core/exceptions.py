"""Domain and infrastructure exception hierarchy."""


class AppError(Exception):
    """Base application exception."""

    def __init__(self, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class ConfigurationError(AppError):
    """Raised when required service configuration is missing or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=503)


class InputValidationError(AppError):
    """Raised when service input fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=422)


class TTSProviderError(AppError):
    """Base exception for text-to-speech provider failures."""


class TTSAuthenticationError(TTSProviderError):
    """Raised when the TTS provider rejects authentication credentials."""

    def __init__(self, message: str = "TTS provider authentication failed") -> None:
        super().__init__(message, status_code=502)


class TTSRateLimitError(TTSProviderError):
    """Raised when the TTS provider rate limit is exceeded."""

    def __init__(self, message: str = "TTS provider rate limit exceeded") -> None:
        super().__init__(message, status_code=429)


class TTSTimeoutError(TTSProviderError):
    """Raised when a TTS provider request times out."""

    def __init__(self, message: str = "TTS provider request timed out") -> None:
        super().__init__(message, status_code=504)


class TTSUnavailableError(TTSProviderError):
    """Raised when the TTS provider is unreachable or returns a server error."""

    def __init__(self, message: str = "TTS provider is currently unavailable") -> None:
        super().__init__(message, status_code=502)


class STTProviderError(AppError):
    """Base exception for speech-to-text provider failures."""


class STTAuthenticationError(STTProviderError):
    """Raised when the STT provider rejects authentication credentials."""

    def __init__(self, message: str = "STT provider authentication failed") -> None:
        super().__init__(message, status_code=502)


class STTRateLimitError(STTProviderError):
    """Raised when the STT provider rate limit is exceeded."""

    def __init__(self, message: str = "STT provider rate limit exceeded") -> None:
        super().__init__(message, status_code=429)


class STTTimeoutError(STTProviderError):
    """Raised when an STT provider request times out."""

    def __init__(self, message: str = "STT provider request timed out") -> None:
        super().__init__(message, status_code=504)


class STTUnavailableError(STTProviderError):
    """Raised when the STT provider is unreachable, errors, or returns invalid data."""

    def __init__(self, message: str = "STT provider is currently unavailable") -> None:
        super().__init__(message, status_code=502)


class LLMProviderError(AppError):
    """Base exception for LLM provider failures."""


class LLMAuthenticationError(LLMProviderError):
    """Raised when the LLM provider rejects authentication credentials."""

    def __init__(self, message: str = "LLM provider authentication failed") -> None:
        super().__init__(message, status_code=502)


class LLMRateLimitError(LLMProviderError):
    """Raised when the LLM provider rate limit is exceeded."""

    def __init__(self, message: str = "LLM provider rate limit exceeded") -> None:
        super().__init__(message, status_code=429)


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM provider request times out."""

    def __init__(self, message: str = "LLM provider request timed out") -> None:
        super().__init__(message, status_code=504)


class LLMUnavailableError(LLMProviderError):
    """Raised when the LLM provider is unreachable or returns a server error."""

    def __init__(self, message: str = "LLM provider is currently unavailable") -> None:
        super().__init__(message, status_code=502)


class LLMMalformedResponseError(LLMProviderError):
    """Raised when the LLM provider returns an unexpected or malformed payload."""

    def __init__(self, message: str = "LLM provider returned a malformed response") -> None:
        super().__init__(message, status_code=502)


class ToolExecutionError(AppError):
    """Raised when a requested tool is disallowed or fails validation."""

    def __init__(self, message: str = "Tool execution rejected") -> None:
        super().__init__(message, status_code=400)


class ClinicNotFoundError(AppError):
    """Raised when a requested clinic_id is not configured in the repository."""

    def __init__(self, clinic_id: str) -> None:
        super().__init__(f"Clinic '{clinic_id}' was not found.", status_code=404)


class DoctorNotFoundError(AppError):
    """Raised when a requested doctor_id does not exist in the specified clinic."""

    def __init__(self, doctor_id: str, clinic_id: str) -> None:
        super().__init__(
            f"Doctor '{doctor_id}' was not found in clinic '{clinic_id}'.",
            status_code=404,
        )


class AppointmentNotFoundError(AppError):
    """Raised when an appointment_id is not found for the specified clinic."""

    def __init__(self, appointment_id: str) -> None:
        super().__init__(f"Appointment '{appointment_id}' was not found.", status_code=404)


class SlotUnavailableError(AppError):
    """Raised when the requested appointment slot is unavailable or already booked."""

    def __init__(self, message: str = "Requested appointment slot is unavailable.") -> None:
        super().__init__(message, status_code=409)


class ScheduleNotConfiguredError(AppError):
    """Raised when a doctor's or clinic's schedule is not configured."""

    def __init__(self, message: str = "Doctor schedule is not configured.") -> None:
        super().__init__(message, status_code=422)


class PatientNotFoundError(AppError):
    """Raised when a patient_id is not found in the specified clinic."""

    def __init__(self, patient_id: str) -> None:
        super().__init__(f"Patient '{patient_id}' was not found.", status_code=404)


class PatientVerificationError(AppError):
    """Raised when private patient data is requested without identity verification."""

    def __init__(
        self,
        message: str = "Caller identity verification is required to access private patient records.",
    ) -> None:
        super().__init__(message, status_code=403)


class NotificationNotFoundError(AppError):
    """Raised when a notification_id is not found in the specified clinic."""

    def __init__(self, notification_id: str) -> None:
        super().__init__(f"Notification '{notification_id}' was not found.", status_code=404)


class NotificationRetryError(AppError):
    """Raised when a notification cannot be retried in its current status."""

    def __init__(self, message: str = "Notification cannot be retried in its current state.") -> None:
        super().__init__(message, status_code=409)


class TelephonyProviderError(AppError):
    """Base exception for Exotel / telephony provider errors."""


class TelephonyAuthenticationError(TelephonyProviderError):
    """Raised when Exotel rejects API credentials or webhook authentication."""

    def __init__(self, message: str = "Telephony authentication failed.") -> None:
        super().__init__(message, status_code=502)


class TelephonyTimeoutError(TelephonyProviderError):
    """Raised when an Exotel API request times out."""

    def __init__(self, message: str = "Telephony provider request timed out.") -> None:
        super().__init__(message, status_code=504)


class TelephonyUnavailableError(TelephonyProviderError):
    """Raised when Exotel API is unreachable or returns an error."""

    def __init__(self, message: str = "Telephony provider is currently unavailable.") -> None:
        super().__init__(message, status_code=502)


class CallSessionNotFoundError(AppError):
    """Raised when a call session is not found for the specified clinic."""

    def __init__(self, call_id: str) -> None:
        super().__init__(f"Call session '{call_id}' was not found.", status_code=404)

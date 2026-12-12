"""Exotel v1 Telephony API adapter implementing TelephonyProvider."""

from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

import httpx

from app.core.config import Settings
from app.core.exceptions import (
    ConfigurationError,
    InputValidationError,
    TelephonyAuthenticationError,
    TelephonyTimeoutError,
    TelephonyUnavailableError,
)
from app.core.logging import get_logger


@dataclass(frozen=True, slots=True)
class ExotelCallResult:
    """Normalized result from Exotel Calls/connect API."""

    exotel_call_sid: str
    status: str


@runtime_checkable
class TelephonyProvider(Protocol):
    """Abstract interface for telephony providers."""

    async def connect_call(
        self,
        *,
        from_number: str,
        to_number: str | None = None,
        caller_id: str,
        flow_url: str | None = None,
        status_callback: str | None = None,
    ) -> ExotelCallResult:
        """Initiate an outbound or transfer call via the telephony provider."""
        ...

    async def health_check(self) -> bool:
        """Verify provider credentials are configured without placing a call."""
        ...


class ExotelClient:
    """Async HTTP client for Exotel v1 Calls/connect API."""

    provider_name = "exotel"

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._logger = get_logger("app.integrations.telephony.exotel")

    def _get_auth(self) -> tuple[str, str, str]:
        sid = (self._settings.EXOTEL_ACCOUNT_SID or "").strip()
        key = (
            self._settings.EXOTEL_API_KEY.get_secret_value().strip()
            if self._settings.EXOTEL_API_KEY
            else ""
        )
        token = (
            self._settings.EXOTEL_API_TOKEN.get_secret_value().strip()
            if self._settings.EXOTEL_API_TOKEN
            else ""
        )
        if not sid or not key or not token:
            raise ConfigurationError(
                "Exotel credentials (EXOTEL_ACCOUNT_SID, EXOTEL_API_KEY, EXOTEL_API_TOKEN) "
                "are not configured."
            )
        return sid, key, token

    async def connect_call(
        self,
        *,
        from_number: str,
        to_number: str | None = None,
        caller_id: str,
        flow_url: str | None = None,
        status_callback: str | None = None,
    ) -> ExotelCallResult:
        """Call POST https://{subdomain}/v1/Accounts/{sid}/Calls/connect.json."""
        sid, key, token = self._get_auth()
        subdomain = self._settings.EXOTEL_SUBDOMAIN.strip()
        url = f"https://{subdomain}/v1/Accounts/{sid}/Calls/connect.json"

        form_data: dict[str, str] = {
            "From": from_number,
            "CallerId": caller_id,
            "CallType": "trans",
        }
        if to_number:
            form_data["To"] = to_number
        elif flow_url:
            form_data["Url"] = flow_url
        else:
            raise InputValidationError("Either to_number or flow_url is required.")

        if status_callback:
            form_data["StatusCallback"] = status_callback

        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    url,
                    auth=(key, token),
                    data=form_data,
                    timeout=self._settings.EXOTEL_TIMEOUT_SECONDS,
                )
            else:
                async with httpx.AsyncClient(timeout=self._settings.EXOTEL_TIMEOUT_SECONDS) as client:
                    response = await client.post(url, auth=(key, token), data=form_data)
        except httpx.TimeoutException as exc:
            self._logger.error("Exotel API request timed out")
            raise TelephonyTimeoutError("Exotel API request timed out.") from exc
        except httpx.RequestError as exc:
            self._logger.error("Exotel API network error: %s", exc.__class__.__name__)
            raise TelephonyUnavailableError("Unable to reach Exotel API.") from exc

        if response.status_code in (401, 403):
            self._logger.warning("Exotel authentication failed (status=%d)", response.status_code)
            raise TelephonyAuthenticationError("Exotel authentication failed.")
        if response.status_code in (400, 422):
            raise InputValidationError(f"Exotel rejected call parameters (status {response.status_code}).")
        if response.status_code >= 400:
            self._logger.error("Exotel API error (status=%d)", response.status_code)
            raise TelephonyUnavailableError(f"Exotel API error (status {response.status_code}).")

        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise TelephonyUnavailableError("Exotel returned invalid JSON.") from exc

        call_obj = payload.get("Call") if isinstance(payload, dict) else None
        if not isinstance(call_obj, dict) or not call_obj.get("Sid"):
            raise TelephonyUnavailableError("Exotel response missing Call Sid.")

        call_sid = str(call_obj["Sid"])
        call_status = str(call_obj.get("Status") or "initiated")
        self._logger.info("Exotel call initiated (sid=%s, status=%s)", call_sid, call_status)
        return ExotelCallResult(exotel_call_sid=call_sid, status=call_status)

    async def health_check(self) -> bool:
        return bool(
            self._settings.EXOTEL_ACCOUNT_SID
            and self._settings.EXOTEL_API_KEY
            and self._settings.EXOTEL_API_TOKEN
        )

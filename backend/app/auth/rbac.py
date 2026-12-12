"""HMAC-SHA256 signed token authentication and clinic-scoped RBAC."""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Callable, Literal

from fastapi import HTTPException, Request, status

from app.core.config import Settings

ClinicRole = Literal["owner", "admin", "receptionist"]


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """Authenticated staff/owner identity with clinic membership."""

    user_id: str
    role: ClinicRole
    clinic_ids: tuple[str, ...]


def _b64_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_signed_token(
    user: AuthenticatedUser,
    secret: str,
    *,
    expires_in_seconds: int = 86400,
) -> str:
    """Create an HMAC-SHA256 signed Bearer token with role and clinic_ids."""
    payload = {
        "sub": user.user_id,
        "role": user.role,
        "clinic_ids": list(user.clinic_ids),
        "exp": int(time.time()) + expires_in_seconds,
    }
    encoded = _b64_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64_encode(sig)}"


def verify_signed_token(token: str, secret: str) -> AuthenticatedUser:
    """Verify HMAC-SHA256 signed token signature, expiry, and claims."""
    parts = token.split(".")
    if len(parts) != 2:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token.",
        )
    encoded, provided_sig = parts
    expected_sig = _b64_encode(
        hmac.new(secret.encode("utf-8"), encoded.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signature.",
        )
    try:
        payload = json.loads(_b64_decode(encoded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token payload.",
        ) from exc

    if not isinstance(payload, dict) or payload.get("exp", 0) < time.time():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
        )

    role = payload.get("role")
    if role not in ("owner", "admin", "receptionist"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid user role.",
        )

    clinic_ids = payload.get("clinic_ids")
    if not isinstance(clinic_ids, list):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing clinic membership claims.",
        )

    return AuthenticatedUser(
        user_id=str(payload.get("sub") or "staff"),
        role=role,
        clinic_ids=tuple(str(c) for c in clinic_ids),
    )


def authenticate_request(request: Request) -> AuthenticatedUser:
    """Authenticate caller via signed RBAC Bearer token or configured dev token."""
    settings: Settings = request.app.state.settings
    auth_secret = (
        settings.AUTH_SECRET_KEY.get_secret_value().strip()
        if settings.AUTH_SECRET_KEY
        else ""
    )
    dev_token = (
        settings.TTS_API_TOKEN.get_secret_value().strip()
        if settings.TTS_API_TOKEN
        else ""
    )

    bearer = ""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        bearer = auth_header[7:].strip()
    api_key = request.headers.get("X-API-Key", "").strip()
    raw_token = bearer or api_key

    if auth_secret:
        if raw_token and "." in raw_token:
            return verify_signed_token(raw_token, auth_secret)
        if dev_token and raw_token and hmac.compare_digest(raw_token, dev_token) and settings.ENVIRONMENT in ("development", "test"):
            return AuthenticatedUser(user_id="dev-admin", role="owner", clinic_ids=("*",))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Valid Bearer authentication token is required.",
        )

    if dev_token:
        if not raw_token or not hmac.compare_digest(raw_token, dev_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API token.",
            )
        return AuthenticatedUser(user_id="dev-admin", role="owner", clinic_ids=("*",))

    if settings.ENVIRONMENT not in ("development", "test"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authentication must be configured outside development.",
        )

    return AuthenticatedUser(user_id="local-dev", role="owner", clinic_ids=("*",))


def require_clinic_role(allowed_roles: tuple[ClinicRole, ...]) -> Callable[[Request], AuthenticatedUser]:
    """Enforce role and clinic_id membership on protected clinic routes."""

    def _dependency(request: Request) -> AuthenticatedUser:
        user = authenticate_request(request)
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this operation.",
            )
        clinic_id = request.path_params.get("clinic_id")
        if clinic_id and "*" not in user.clinic_ids and clinic_id not in user.clinic_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User does not have access to this clinic.",
            )
        return user

    return _dependency

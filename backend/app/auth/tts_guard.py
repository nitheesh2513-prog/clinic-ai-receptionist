"""Authentication, RBAC clinic-membership, and rate-limiting guards."""

from fastapi import HTTPException, Request, status

from app.auth.rbac import authenticate_request
from app.core.rate_limit import SlidingWindowRateLimiter


def verify_tts_access(request: Request) -> None:
    """Verify caller authorization, clinic membership, and rate limiting."""
    user = authenticate_request(request)
    clinic_id = request.path_params.get("clinic_id")
    if clinic_id and "*" not in user.clinic_ids and clinic_id not in user.clinic_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not have access to this clinic.",
        )

    limiter: SlidingWindowRateLimiter | None = getattr(
        request.app.state, "tts_rate_limiter", None
    )
    if limiter is not None:
        client_ip = request.client.host if request.client else "unknown"
        limiter.check(client_ip)

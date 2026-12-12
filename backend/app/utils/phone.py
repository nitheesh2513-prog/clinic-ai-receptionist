"""Phone number validation, normalization, and masking utilities."""

import re

_INDIAN_MOBILE_10_RE = re.compile(r"^[6-9]\d{9}$")


def normalize_phone_number(raw_phone: str) -> str:
    """Validate and normalize Indian (and standard E.164) phone numbers.

    - 10-digit Indian mobile starting with 6-9 -> +91XXXXXXXXXX
    - 0XXXXXXXXXX -> +91XXXXXXXXXX
    - 91XXXXXXXXXX (12 digits) -> +91XXXXXXXXXX
    - +91XXXXXXXXXX -> +91XXXXXXXXXX
    - Other valid +<country><number> (7-15 digits) -> +<digits>
    """
    cleaned = re.sub(r"[\s\-().]", "", raw_phone.strip())
    if not cleaned:
        raise ValueError("Phone number cannot be empty.")

    has_plus = cleaned.startswith("+")
    digits = cleaned[1:] if has_plus else cleaned

    if not digits.isdigit():
        raise ValueError("Phone number must contain only digits and optional leading '+'.")

    # Indian mobile normalization
    if not has_plus and len(digits) == 10:
        if not _INDIAN_MOBILE_10_RE.match(digits):
            raise ValueError("Invalid 10-digit Indian mobile number.")
        return f"+91{digits}"

    if not has_plus and len(digits) == 11 and digits.startswith("0"):
        ten = digits[1:]
        if not _INDIAN_MOBILE_10_RE.match(ten):
            raise ValueError("Invalid Indian mobile number.")
        return f"+91{ten}"

    if len(digits) == 12 and digits.startswith("91"):
        ten = digits[2:]
        if not _INDIAN_MOBILE_10_RE.match(ten):
            raise ValueError("Invalid Indian mobile number with +91 prefix.")
        return f"+91{ten}"

    if has_plus and 7 <= len(digits) <= 15:
        return f"+{digits}"

    raise ValueError("Invalid phone number format. Expected an Indian mobile number or E.164 format.")


def mask_phone_number(normalized_phone: str) -> str:
    """Return a privacy-safe masked phone number (e.g. +91******3210)."""
    if len(normalized_phone) <= 4:
        return "****"
    prefix = normalized_phone[:3] if normalized_phone.startswith("+") else ""
    visible_tail = normalized_phone[-4:]
    masked_len = max(2, len(normalized_phone) - len(prefix) - 4)
    return f"{prefix}{'*' * masked_len}{visible_tail}"

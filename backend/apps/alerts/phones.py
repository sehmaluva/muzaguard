"""Phone number normalization and utility helpers for SMS, USSD, and WhatsApp."""

import re
from apps.iks.phones import hash_phone


def normalize_phone(raw_phone: str) -> str:
    """Normalize phone numbers to standard E.164 format.

    Specialized for Zimbabwe (+263) mobile networks (Econet 077/078, NetOne 071,
    Telecel 073) while seamlessly preserving valid international numbers.
    """
    if not raw_phone:
        return ""

    cleaned = raw_phone.strip()
    # Remove whitespace, dashes, parentheses, dots
    cleaned = re.sub(r"[\s\-\(\)\.]", "", cleaned)

    # If starts with +, strip + temporarily to inspect digits
    has_plus = cleaned.startswith("+")
    digits = cleaned.lstrip("+")

    if not digits.isdigit():
        # Fallback if non-digit characters remain
        return raw_phone.strip()

    # Domestic Zimbabwe mobile numbers: 07x xxx xxxx (10 digits starting with 07)
    if digits.startswith("0") and len(digits) == 10:
        return f"+263{digits[1:]}"

    # Zimbabwe without plus: 263 7x xxx xxxx (12 digits starting with 263)
    if digits.startswith("263") and len(digits) == 12:
        return f"+{digits}"

    # Zimbabwe 9 digits starting with 7 (e.g. 771234567)
    if digits.startswith("7") and len(digits) == 9:
        return f"+263{digits}"

    # General international number
    return f"+{digits}" if has_plus or len(digits) > 10 else f"+{digits}"

import re

from apps.core.phone_crypto import redact_phones


def sanitize_error(text: str | None) -> str:
    """Mask tokens, API keys, and bearer credentials from error strings.

    Prevents raw exception details (e.g., Python header validation errors)
    from leaking secret keys to frontend users or logs.
    """
    if not text:
        return ""
    cleaned = str(text)
    # Mask raw byte repr Bearer tokens: b'Bearer ...'
    cleaned = re.sub(
        r"b['\"]Bearer[^'\"]+['\"]",
        "Bearer [REDACTED]",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Mask standard Bearer tokens
    cleaned = re.sub(
        r"(Bearer\s+)[A-Za-z0-9_.\-]+",
        r"\g<1>[REDACTED]",
        cleaned,
        flags=re.IGNORECASE,
    )
    # Mask Meta WhatsApp System User tokens (start with EAA)
    cleaned = re.sub(r"EAA[a-zA-Z0-9_\-]+", "[REDACTED_META_TOKEN]", cleaned)
    # Mask Africa's Talking API keys (start with atsk_)
    cleaned = re.sub(r"atsk_[a-zA-Z0-9_\-]+", "[REDACTED_AT_KEY]", cleaned)
    # Mask generic key/token URL parameters
    cleaned = re.sub(
        r"((?:token|api_key|password|secret)=)[^\s&]+",
        r"\g<1>[REDACTED]",
        cleaned,
        flags=re.IGNORECASE,
    )
    return redact_phones(cleaned)

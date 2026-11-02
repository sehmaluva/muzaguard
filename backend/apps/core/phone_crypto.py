"""Authenticated encryption and keyed hashes for phone numbers.

Plaintext numbers are never stored. Each normalised E.164 value is encrypted
with Fernet (AES-128-CBC + HMAC) and looked up by a separate HMAC-SHA256.
The first ``PHONE_ENCRYPTION_KEY`` encrypts; every comma-separated key can
decrypt, so a deployment can rotate by prefixing a new key.

Reporter rows that already hold a plain SHA-256 digest cannot be reversed.
``plan_legacy_phone`` reports those as ``unmigrated_sha256`` and the IKS
migration copies the digest into ``reporter_phone_legacy_sha256`` without
turning it into a keyed hash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

_E164 = re.compile(r"^\+[1-9]\d{7,14}$")
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_PHONE_PATTERNS = (
    re.compile(r"\+\d{8,15}"),
    # 263 + optional trunk 0 + 9-digit national number (26377… or 263077…).
    re.compile(r"(?<!\d)2630?\d{9}(?!\d)"),
    re.compile(r"(?<!\d)0\d{9}(?!\d)"),
)
_GATEWAY_PHONE_KEYS = {
    "to",
    "from",
    "number",
    "phone",
    "phone_number",
    "recipient",
    "recipient_id",
    "recipient_phone",
    "wa_id",
    "input",
    "msisdn",
}


class InvalidPhone(ValueError):
    """Raised when a value cannot be normalised to E.164."""


def _dev_keys_allowed() -> bool:
    if getattr(settings, "PHONE_KEYS_REQUIRED", False):
        return False
    return bool(getattr(settings, "DEBUG", False) or getattr(settings, "TESTING", False))


def _dev_material(purpose: str) -> str:
    secret = getattr(settings, "SECRET_KEY", "") or "dev"
    return f"muzaguard-dev-{purpose}:{secret}"


def _fernet_key_bytes(material: str) -> bytes:
    raw = material.strip().encode("utf-8")
    try:
        from cryptography.fernet import Fernet

        Fernet(raw)
        return raw
    except Exception:
        return base64.urlsafe_b64encode(hashlib.sha256(raw).digest())


def _encryption_materials() -> list[str]:
    raw = (getattr(settings, "PHONE_ENCRYPTION_KEY", "") or "").strip()
    if not raw:
        if _dev_keys_allowed():
            return [_dev_material("phone-encryption")]
        raise ImproperlyConfigured(
            "PHONE_ENCRYPTION_KEY must be set when DJANGO_DEBUG is false."
        )
    return [part.strip() for part in raw.split(",") if part.strip()]


def _hash_key_bytes() -> bytes:
    raw = (getattr(settings, "PHONE_HASH_KEY", "") or "").strip()
    if not raw:
        if _dev_keys_allowed():
            raw = _dev_material("phone-hash")
        else:
            raise ImproperlyConfigured(
                "PHONE_HASH_KEY must be set when DJANGO_DEBUG is false."
            )
    return raw.encode("utf-8")


def _fernet():
    from cryptography.fernet import Fernet, MultiFernet

    keys = [Fernet(_fernet_key_bytes(material)) for material in _encryption_materials()]
    return MultiFernet(keys)


def using_dev_phone_keys() -> bool:
    encryption = (getattr(settings, "PHONE_ENCRYPTION_KEY", "") or "").strip()
    hash_key = (getattr(settings, "PHONE_HASH_KEY", "") or "").strip()
    return _dev_keys_allowed() and (not encryption or not hash_key)


def warn_if_dev_phone_keys() -> None:
    if getattr(settings, "TESTING", False):
        return
    if using_dev_phone_keys():
        logger.warning(
            "PHONE_ENCRYPTION_KEY or PHONE_HASH_KEY is unset; "
            "development keys derived from SECRET_KEY are in use. "
            "Set both before migrating a production database."
        )


def normalize_phone(raw_phone: str) -> str:
    """Normalise to E.164, with Zimbabwe domestic numbers mapped to +263.

    Meta's webhook ``from`` / ``wa_id`` is digits with no plus (``2637…``).
    Some gateways also keep the trunk 0 after the country code
    (``26307…``). Both become the same ``+2637…`` value the web app stores,
    so a hash lookup finds the existing recipient.

    Returns an empty string when the value is not a plausible phone number.
    """
    if not raw_phone:
        return ""

    cleaned = re.sub(r"[\s\-\(\)\.]", "", str(raw_phone).strip())
    digits = cleaned.lstrip("+")
    if not digits.isdigit():
        return ""

    if digits.startswith("0") and len(digits) == 10:
        candidate = f"+263{digits[1:]}"
    elif digits.startswith("2630") and len(digits) == 13:
        # Country code plus a domestic trunk 0, then the 9-digit national number.
        candidate = f"+263{digits[4:]}"
    elif digits.startswith("263") and len(digits) == 12:
        candidate = f"+{digits}"
    elif digits.startswith("7") and len(digits) == 9:
        candidate = f"+263{digits}"
    else:
        candidate = f"+{digits}"

    if not _E164.fullmatch(candidate):
        return ""
    return candidate


def require_e164(raw_phone: str) -> str:
    normalized = normalize_phone(raw_phone)
    if not normalized:
        raise InvalidPhone("Enter a valid phone number.")
    return normalized


def hash_phone(raw_phone: str) -> str:
    """HMAC-SHA256 of the normalised E.164 number, or '' if it is not a number."""
    normalized = normalize_phone(raw_phone)
    if not normalized:
        return ""
    digest = hmac.new(_hash_key_bytes(), normalized.encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()


def encrypt_phone(raw_phone: str) -> str:
    normalized = require_e164(raw_phone)
    token = _fernet().encrypt(normalized.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_phone(token: str) -> str:
    if not token:
        return ""
    plaintext = _fernet().decrypt(str(token).encode("utf-8"))
    return plaintext.decode("utf-8")


def mask_phone(raw_phone: str) -> str:
    """Mask an E.164 number, e.g. +263771234589 -> '+263 77 *** **89'."""
    normalized = normalize_phone(raw_phone)
    if not normalized:
        return ""
    digits = normalized[1:]
    if digits.startswith("263") and len(digits) == 12:
        national = digits[3:]
        return f"+263 {national[:2]} *** **{national[-2:]}"
    if len(digits) <= 4:
        return "+***"
    return f"+{digits[:3]} *** **{digits[-2:]}"


def mask_stored_phone(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return mask_phone(decrypt_phone(ciphertext))
    except Exception:
        logger.warning("Stored phone ciphertext could not be decrypted.")
        return ""


def phone_visible_to_user(user, ciphertext: str) -> str:
    """Masked number for admins. Everyone else receives an empty string."""
    from apps.core.models import Profile
    from apps.core.permissions import has_minimum_role

    if not has_minimum_role(user, Profile.ROLE_ADMIN):
        return ""
    return mask_stored_phone(ciphertext)


def redact_phones(value: str) -> str:
    if not value:
        return value
    redacted = str(value)
    for pattern in _PHONE_PATTERNS:
        redacted = pattern.sub("[redacted-phone]", redacted)
    return redacted


def redact_gateway_payload(payload):
    """Remove subscriber numbers from provider responses before they leave the server."""
    if isinstance(payload, dict):
        cleaned = {}
        for key, item in payload.items():
            if str(key).lower() in _GATEWAY_PHONE_KEYS:
                cleaned[key] = "[redacted-phone]"
            else:
                cleaned[key] = redact_gateway_payload(item)
        return cleaned
    if isinstance(payload, list):
        return [redact_gateway_payload(item) for item in payload]
    if isinstance(payload, str):
        return redact_phones(payload)
    return payload


def record_phone_audit(user, instance, action: str) -> None:
    """Who changed which row, and when. The number itself is never written."""
    from apps.core.models import AuditLog

    username = ""
    actor = None
    if getattr(user, "is_authenticated", False):
        actor = user
        username = user.get_username()
    detail = {
        "phone_update": "phone number replaced",
        "phone_set": "phone number set",
    }.get(action, "phone number changed")
    AuditLog.objects.create(
        actor=actor,
        actor_label=username,
        action=action,
        target_model=f"{instance._meta.app_label}.{instance._meta.model_name}",
        target_id=str(instance.pk),
        detail=detail,
    )


@dataclass(frozen=True)
class LegacyPhonePlan:
    ciphertext: str
    keyed_hash: str
    legacy_sha256: str
    status: str


def plan_legacy_phone(raw: str | None, seen_hashes: set | None = None) -> LegacyPhonePlan:
    """Classify a stored plaintext number or plain SHA-256 digest.

    Status values:
    - ``empty``: nothing stored
    - ``migrated``: normalised, encrypted, and keyed-hashed
    - ``duplicate``: same normalised number already claimed in ``seen_hashes``
    - ``unmigrated_sha256``: 64-hex digest that cannot be reversed
    - ``invalid``: not a phone number and not a SHA-256 digest
    """
    value = (raw or "").strip()
    if not value:
        return LegacyPhonePlan("", "", "", "empty")
    if _SHA256.fullmatch(value):
        return LegacyPhonePlan("", "", value.lower(), "unmigrated_sha256")
    normalized = normalize_phone(value)
    if not normalized:
        return LegacyPhonePlan("", "", "", "invalid")
    digest = hash_phone(normalized)
    if seen_hashes is not None and digest in seen_hashes:
        return LegacyPhonePlan("", "", "", "duplicate")
    if seen_hashes is not None:
        seen_hashes.add(digest)
    return LegacyPhonePlan(encrypt_phone(normalized), digest, "", "migrated")


class PhoneRedactingFilter(logging.Filter):
    """Strip phone-shaped substrings from log records and tracebacks."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str):
                record.msg = redact_phones(record.msg)
            args = record.args
            if isinstance(args, tuple):
                record.args = tuple(
                    redact_phones(item) if isinstance(item, str) else item for item in args
                )
            elif isinstance(args, dict):
                record.args = {
                    key: redact_phones(item) if isinstance(item, str) else item
                    for key, item in args.items()
                }
            cached = getattr(record, "message", None)
            if isinstance(cached, str):
                record.message = redact_phones(cached)
            if record.exc_info:
                import traceback

                text = "".join(traceback.format_exception(*record.exc_info))
                record.exc_text = redact_phones(text)
                record.exc_info = None
            elif isinstance(getattr(record, "exc_text", None), str):
                record.exc_text = redact_phones(record.exc_text)
        except Exception:
            return True
        return True


def install_phone_log_redaction() -> None:
    if getattr(logging.Logger, "_muzaguard_phone_redaction", False):
        return
    original = logging.Logger.handle

    def handle(self, record):
        PhoneRedactingFilter().filter(record)
        return original(self, record)

    logging.Logger.handle = handle
    logging.Logger._muzaguard_phone_redaction = True

"""Who may file an indigenous flood-sign report.

Self-registration always stores a community member. Village head, ward
coordinator (chief), and IKS provider are trusted only after an admin or
coordinator sets that role in the directory.
"""

from __future__ import annotations

TRUSTED_COMMUNITY_ROLES = frozenset({"village_head", "ward_coordinator", "iks_provider"})
ALERT_ONLY_ROLES = frozenset({"community_member", "resident", "ngo_partner", ""})

UNTRUSTED_MESSAGE = (
    "MuzaGuard: IKS reports need an admin-approved provider, village head, or ward coordinator."
)


def find_recipient(phone: str):
    from apps.alerts.models import AlertRecipient
    from apps.alerts.phones import normalize_phone
    from apps.core.phone_crypto import hash_phone

    normalized = normalize_phone(phone or "")
    if not normalized:
        return None
    return AlertRecipient.objects.filter(phone_hash=hash_phone(normalized)).first()


def is_trusted_reporter(recipient) -> bool:
    if recipient is None:
        return False
    if not getattr(recipient, "is_active", False):
        return False
    from apps.alerts.models import AlertRecipient

    if recipient.registration_status != AlertRecipient.STATUS_COMPLETE:
        return False
    return (recipient.community_role or "") in TRUSTED_COMMUNITY_ROLES


def channel_block_reason(phone: str) -> str:
    """Empty when this phone may file a USSD, SMS, or WhatsApp flood sign.

    A finished community member is not an IKS reporter. Village head, ward
    coordinator (chief), and IKS provider are. A number with no completed
    registration can still leave an observation.
    """

    recipient = find_recipient(phone)
    if recipient is None:
        return ""
    from apps.alerts.models import AlertRecipient

    if (
        recipient.registration_status == AlertRecipient.STATUS_COMPLETE
        and not is_trusted_reporter(recipient)
    ):
        return UNTRUSTED_MESSAGE
    return ""

"""Trusted flood-sign reporters are registered village heads and ward coordinators."""

from apps.alerts.models import AlertRecipient
from apps.alerts.phones import normalize_phone
from apps.alerts.registration import ROLE_COORDINATOR, ROLE_HEAD
from apps.core.phone_crypto import hash_phone

TRUSTED_ROLES = (ROLE_HEAD, ROLE_COORDINATOR)
REJECTION = "Only a registered trusted reporter can send a flood sign."


def grant_trusted_reporter(phone: str, ward: str = "ward_1"):
    """Register or promote a number as a trusted flood-sign reporter."""

    normalized = normalize_phone(phone or "")
    if not normalized:
        return None
    recipient = AlertRecipient.objects.filter(phone_hash=hash_phone(normalized)).first()
    if recipient is None:
        recipient = AlertRecipient(name="Trusted reporter", ward=ward)
        recipient.set_phone(normalized)
    recipient.community_role = ROLE_HEAD
    recipient.is_active = True
    recipient.registration_status = AlertRecipient.STATUS_COMPLETE
    if not recipient.ward:
        recipient.ward = ward
    recipient.save()
    return recipient


def trusted_recipient(phone: str):
    normalized = normalize_phone(phone or "")
    if not normalized:
        return None
    recipient = AlertRecipient.objects.filter(phone_hash=hash_phone(normalized)).first()
    if recipient is None or not recipient.is_active:
        return None
    if recipient.registration_status != AlertRecipient.STATUS_COMPLETE:
        return None
    if recipient.community_role not in TRUSTED_ROLES:
        return None
    return recipient

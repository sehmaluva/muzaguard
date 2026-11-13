"""Staff attention for a pending warning.

A duty notice is not a public flood warning. Acknowledgement does not approve
the warning. The backup timer is one Celery countdown per warning, not a
database poll. Provider acceptance is the gateway id, not proof the handset
received the SMS.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.alerts.models import Alert, DutyContact, StaffNotice
from apps.alerts.sanitizer import sanitize_error

logger = logging.getLogger(__name__)


def attention_minutes() -> float:
    """Demo default. Not a validated operational policy."""

    return float(getattr(settings, "COORDINATOR_ATTENTION_MINUTES", 15))


def _ward_for(device_id: str) -> tuple[str, str]:
    from apps.alerts.site import effective_real_ward
    from apps.monitoring.models import MonitoringNode

    node = MonitoringNode.objects.filter(device_id=device_id).first()
    if node is None:
        return "", "No station record exists, so no duty coordinator was messaged."
    if node.is_simulated:
        return "", "This station is simulated, so no duty coordinator was messaged."
    ward, block = effective_real_ward(node.ward)
    if block:
        return "", block
    return ward, ""


def _skip(alert, kind, version, note):
    StaffNotice.objects.get_or_create(
        alert=alert,
        kind=kind,
        version=version,
        defaults={"status": StaffNotice.STATUS_SKIPPED, "note": note, "attempts": 0},
    )
    alert.routing_note = note
    if kind == StaffNotice.KIND_DUTY and alert.attention_status != Alert.ATTENTION_ACKNOWLEDGED:
        alert.attention_status = Alert.ATTENTION_UNROUTED
    alert.save(update_fields=["routing_note", "attention_status"])


def send_staff_notice(alert_id: int, version: int, kind: str) -> str:
    """Send one staff SMS, or record why nobody was messaged.

    The alert row is locked for the whole attempt, including the provider
    call, so a second worker sees the recorded result instead of sending again.
    Returns a short outcome: accepted, failed, skipped, duplicate, cancelled,
    acknowledged, or missing. Provider acceptance is not handset delivery.
    """

    from apps.alerts.services import _message_id, get_sms_client

    with transaction.atomic():
        alert = Alert.objects.select_for_update().filter(pk=alert_id).first()
        if alert is None:
            return "missing"
        if alert.status != Alert.STATUS_PENDING or alert.attention_version != version:
            return "cancelled"
        if kind == StaffNotice.KIND_BACKUP and alert.attention_acknowledged_at:
            return "acknowledged"
        ward, block = _ward_for(alert.device_id)
        if block:
            _skip(alert, kind, version, block)
            return "skipped"
        contact = DutyContact.objects.filter(ward=ward, slot=kind, is_active=True).first()
        if contact is None:
            label = "duty coordinator" if kind == StaffNotice.KIND_DUTY else "backup coordinator"
            _skip(
                alert,
                kind,
                version,
                f"No {label} is configured for this ward. Other people were not messaged.",
            )
            return "skipped"

        notice = (
            StaffNotice.objects.select_for_update()
            .filter(alert=alert, kind=kind, version=version)
            .first()
        )
        if notice is not None and notice.status == StaffNotice.STATUS_ACCEPTED:
            return "duplicate"
        if notice is not None and notice.attempts >= 3 and notice.status == StaffNotice.STATUS_FAILED:
            return "failed"
        if notice is None:
            notice = StaffNotice(alert=alert, kind=kind, version=version, status=StaffNotice.STATUS_FAILED)
        phone = contact.phone_number
        notice.recipient_name = contact.name
        notice.set_phone(phone)
        notice.attempts += 1
        notice.status = StaffNotice.STATUS_FAILED
        notice.save()

        if kind == StaffNotice.KIND_BACKUP:
            body = (
                f"MuzaGuard backup notice, not a public warning: station {alert.device_id} "
                f"is {alert.risk_level} and has not been acknowledged. "
                "Approval is still required before any community SMS."
            )
        else:
            body = (
                f"MuzaGuard coordinator notice, not a public warning: station {alert.device_id} "
                f"is {alert.risk_level} and is waiting for approval. "
                "Please open the dashboard. This message does not warn the community."
            )
        try:
            response = get_sms_client().send_sms(phone, body)
            message_id = _message_id(response)
        except Exception as exc:
            logger.exception("Staff notice failed for alert %s", alert_id)
            notice.error_message = sanitize_error(str(exc))[:500]
            notice.save(update_fields=["error_message"])
            return "failed"
        if not message_id:
            notice.error_message = "SMS gateway returned no acceptance id. Handset delivery was not confirmed."
            notice.save(update_fields=["error_message"])
            return "failed"
        now = timezone.now()
        notice.status = StaffNotice.STATUS_ACCEPTED
        notice.provider_message_id = str(message_id)[:255]
        notice.accepted_at = now
        notice.error_message = ""
        notice.save(update_fields=["status", "provider_message_id", "accepted_at", "error_message"])
        if kind == StaffNotice.KIND_BACKUP:
            alert.attention_status = Alert.ATTENTION_ESCALATED
            alert.attention_escalated_at = now
            alert.save(update_fields=["attention_status", "attention_escalated_at"])
        return "accepted"


def arm_attention(alert_id: int) -> None:
    """Queue the duty notice and one backup countdown. Safe to call more than once."""

    from apps.alerts.tasks import deliver_duty_notice, run_backup_escalation

    alert = Alert.objects.filter(pk=alert_id, status=Alert.STATUS_PENDING).first()
    if alert is None:
        return
    countdown = max(1, int(attention_minutes() * 60))
    try:
        deliver_duty_notice.delay(alert.pk, alert.attention_version)
        run_backup_escalation.apply_async(
            args=[alert.pk, alert.attention_version],
            countdown=countdown,
        )
    except Exception:
        logger.warning(
            "Celery worker is not accepting tasks for alert %s. Sending the duty notice in this process.",
            alert_id,
        )
        try:
            deliver_duty_notice.apply(args=[alert.pk, alert.attention_version])
        except Exception:
            logger.exception("Duty notice could not be sent for alert %s", alert_id)
            Alert.objects.filter(pk=alert_id).update(
                routing_note="Celery worker is not running, and the duty notice could not be sent in this process."
            )


def rearm_due_attention() -> int:
    """One scan when a worker starts. Not a repeating database poll."""

    from apps.alerts.tasks import deliver_duty_notice, run_backup_escalation

    now = timezone.now()
    limit = timedelta(minutes=attention_minutes())
    armed = 0
    pending = Alert.objects.filter(
        status=Alert.STATUS_PENDING,
        attention_acknowledged_at__isnull=True,
    )
    for alert in pending.iterator():
        queued = alert.queued_at or alert.created_at
        due = queued + limit
        delay = max(0, int((due - now).total_seconds()))
        try:
            if not StaffNotice.objects.filter(
                alert=alert,
                kind=StaffNotice.KIND_DUTY,
                version=alert.attention_version,
                status=StaffNotice.STATUS_ACCEPTED,
            ).exists():
                deliver_duty_notice.delay(alert.pk, alert.attention_version)
            run_backup_escalation.apply_async(
                args=[alert.pk, alert.attention_version],
                countdown=delay,
            )
            armed += 1
        except Exception:
            logger.exception("Could not rearm attention for alert %s", alert.pk)
    return armed


def acknowledge_attention(alert_id: int, user):
    from apps.alerts.services import ApprovalError

    with transaction.atomic():
        alert = Alert.objects.select_for_update().filter(pk=alert_id).first()
        if alert is None:
            raise ApprovalError("That warning was not found.", status_code=404)
        if alert.status != Alert.STATUS_PENDING:
            raise ApprovalError(
                "Only a warning that still needs approval can be acknowledged.",
                status_code=409,
            )
        if alert.attention_acknowledged_at:
            raise ApprovalError(
                "This warning is already acknowledged. Approval is still required.",
                status_code=409,
            )
        alert.attention_acknowledged_at = timezone.now()
        alert.attention_acknowledged_by = user
        alert.attention_status = Alert.ATTENTION_ACKNOWLEDGED
        alert.save(
            update_fields=[
                "attention_acknowledged_at",
                "attention_acknowledged_by",
                "attention_status",
            ]
        )
        return alert


def close_attention(alert) -> None:
    """Bump the version so a countdown that is already queued does not send."""

    alert.attention_version = (alert.attention_version or 1) + 1

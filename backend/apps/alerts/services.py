"""Manual flood-alert triggering and escalation workflows."""

from datetime import timedelta
import logging

from django.conf import settings
from django.utils import timezone

from apps.forecasting.decision import assess_flood_risk

from .africastalking_client import AfricasTalkingClient
from .models import Alert, AlertRecipient

logger = logging.getLogger(__name__)


class NoActivePrimaryRecipients(Exception):
    """Raised when a high-risk alert has nobody configured to receive it."""


def _message_id(response):
    if not isinstance(response, dict):
        return None
    if response.get("sandbox_message_id"):
        return response["sandbox_message_id"]
    data = response.get("SMSMessageData", {})
    recipients = data.get("Recipients", []) if isinstance(data, dict) else []
    if recipients and isinstance(recipients[0], dict):
        return recipients[0].get("messageId") or recipients[0].get("message_id")
    return response.get("message_id")


def _send_alert(*, device_id, assessment, phone_number, message, client):
    try:
        response = client.send_sms(phone_number, message)
        message_id = _message_id(response)
        delivery_status = Alert.STATUS_SENT if message_id else Alert.STATUS_FAILED
    except Exception:
        logger.exception("Failed to send alert SMS to %s", phone_number)
        message_id = None
        delivery_status = Alert.STATUS_FAILED
    return Alert.objects.create(
        device_id=device_id,
        risk_level=assessment.risk_level,
        forecast_status=assessment.status,
        confidence=assessment.confidence,
        explanation=assessment.explanation,
        message_sent=message,
        channel=Alert.CHANNEL_SMS,
        recipient_phone=phone_number,
        status=delivery_status,
        sandbox_message_id=message_id,
        sent_at=timezone.now() if delivery_status == Alert.STATUS_SENT else None,
    )


def trigger_alert_for_device(device_id: str) -> list[Alert]:
    assessment = assess_flood_risk(device_id)
    if assessment.risk_level != Alert.RISK_HIGH:
        return []
    reason = assessment.explanation.strip() or "The latest forecast indicates severe flood conditions."
    message = f"Muzaguard ALERT: Device {device_id} is at HIGH flood risk. Reason: {reason}"
    client = AfricasTalkingClient()
    recipients = list(
        AlertRecipient.objects.filter(
            role=AlertRecipient.ROLE_PRIMARY, is_active=True
        )
    )
    if not recipients:
        raise NoActivePrimaryRecipients(
            "High flood risk detected, but no active primary alert recipients are configured."
        )
    return [
        _send_alert(
            device_id=device_id,
            assessment=assessment,
            phone_number=recipient.phone_number,
            message=message,
            client=client,
        )
        for recipient in recipients
    ]


def check_and_escalate_unacknowledged_alerts() -> list[Alert]:
    minutes = float(getattr(settings, "ALERTS_ESCALATION_MINUTES", 15))
    cutoff = timezone.now() - timedelta(minutes=minutes)
    originals = list(
        Alert.objects.filter(
            status=Alert.STATUS_SENT,
            sent_at__lt=cutoff,
            acknowledged_at__isnull=True,
        )
    )
    secondary = list(
        AlertRecipient.objects.filter(role=AlertRecipient.ROLE_SECONDARY, is_active=True)
    )
    client = AfricasTalkingClient()
    for original in originals:
        message = (
            f"Muzaguard ESCALATION: Alert for device {original.device_id} remains unacknowledged. "
            f"Risk: {original.risk_level.upper()}. Reason: {original.explanation}"
        )
        for recipient in secondary:
            _send_alert(
                device_id=original.device_id,
                assessment=original,
                phone_number=recipient.phone_number,
                message=message,
                client=client,
            )
        original.status = Alert.STATUS_ESCALATED
        original.escalated_at = timezone.now()
        original.save(update_fields=["status", "escalated_at"])
    return originals

"""Queue flood warnings for human approval, then send bilingual SMS."""

from datetime import timedelta
import logging
import os

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.forecasting.decision import assess_flood_risk

from .africastalking_client import AfricasTalkingClient
from .models import Alert, AlertRecipient
from .twilio_client import TwilioClient

logger = logging.getLogger(__name__)


def get_sms_client():
    provider = getattr(settings, "SMS_PROVIDER", os.environ.get("SMS_PROVIDER", "")).lower()
    if provider == "twilio" or (provider != "africastalking" and getattr(settings, "TWILIO_ACCOUNT_SID", None)):
        return TwilioClient()
    return AfricasTalkingClient()


class NoActivePrimaryRecipients(Exception):
    """Raised when a high-risk alert has nobody configured to receive it."""


class ApprovalError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _message_id(response):
    if not isinstance(response, dict):
        return None
    if response.get("sandbox_message_id"):
        return response["sandbox_message_id"]
    if response.get("sid"):
        return response["sid"]
    data = response.get("SMSMessageData", {})
    recipients = data.get("Recipients", []) if isinstance(data, dict) else []
    if recipients and isinstance(recipients[0], dict):
        return recipients[0].get("messageId") or recipients[0].get("message_id")
    return response.get("message_id")


def bilingual_warning(device_id: str, explanation: str):
    shona = (
        f"Muzaguard: Yambiro yemvura pa {device_id}. "
        "Rwizi rwuri kukwira. Endai panzvimbo yakakwirira."
    )
    english = (
        f"Muzaguard: Flood warning at {device_id}. {explanation} "
        "Move to higher ground."
    )
    return shona, english, f"{shona}\n{english}"


def _send_alert(
    *,
    device_id,
    risk_level,
    forecast_status,
    confidence,
    explanation,
    phone_number,
    message,
    client,
):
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
        risk_level=risk_level,
        forecast_status=forecast_status,
        confidence=confidence,
        explanation=explanation,
        message_sent=message,
        channel=Alert.CHANNEL_SMS,
        recipient_phone=phone_number,
        status=delivery_status,
        sandbox_message_id=message_id,
        sent_at=timezone.now() if delivery_status == Alert.STATUS_SENT else None,
    )


def trigger_alert_for_device(device_id: str) -> list[Alert]:
    """Queue a warning. SMS is sent only after a coordinator approves it."""

    assessment = assess_flood_risk(device_id)
    if assessment.risk_level != Alert.RISK_HIGH:
        return []
    recipients = list(
        AlertRecipient.objects.filter(role=AlertRecipient.ROLE_PRIMARY, is_active=True)
    )
    if not recipients:
        raise NoActivePrimaryRecipients(
            "High flood risk detected, but no active primary alert recipients are configured."
        )
    reason = assessment.explanation.strip() or "The latest forecast indicates severe flood conditions."
    shona, english, combined = bilingual_warning(device_id, reason)
    now = timezone.now()
    return [
        Alert.objects.create(
            device_id=device_id,
            risk_level=assessment.risk_level,
            forecast_status=assessment.status,
            confidence=assessment.confidence,
            explanation=reason,
            message_sent=combined,
            message_shona=shona,
            message_english=english,
            channel=Alert.CHANNEL_SMS,
            recipient_phone=recipient.phone_number,
            status=Alert.STATUS_PENDING,
            breach_detected_at=now,
            queued_at=now,
        )
        for recipient in recipients
    ]


def approve_alert(alert_id: int, user, reason: str) -> Alert:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ApprovalError("Say why this warning is being approved.")
    alert = get_object_or_404(Alert, pk=alert_id)
    if alert.status != Alert.STATUS_PENDING:
        raise ApprovalError("Only a queued warning can be approved.", status_code=409)
    alert.approval_reason = cleaned
    alert.approved_by = user
    alert.approved_at = timezone.now()
    client = get_sms_client()
    try:
        response = client.send_sms(alert.recipient_phone, alert.message_sent)
        message_id = _message_id(response)
        alert.status = Alert.STATUS_SENT if message_id else Alert.STATUS_FAILED
        alert.sandbox_message_id = message_id
        alert.sent_at = timezone.now() if alert.status == Alert.STATUS_SENT else None
    except Exception:
        logger.exception("Failed to send approved alert %s", alert.pk)
        alert.status = Alert.STATUS_FAILED
        alert.sandbox_message_id = None
        alert.sent_at = None
    alert.save()
    return alert


def reject_alert(alert_id: int, user, reason: str) -> Alert:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ApprovalError("Say why this warning is being rejected.")
    alert = get_object_or_404(Alert, pk=alert_id)
    if alert.status != Alert.STATUS_PENDING:
        raise ApprovalError("Only a queued warning can be rejected.", status_code=409)
    alert.status = Alert.STATUS_REJECTED
    alert.approval_reason = cleaned
    alert.approved_by = user
    alert.rejected_at = timezone.now()
    alert.save()
    return alert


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
    client = get_sms_client()
    for original in originals:
        message = (
            f"Muzaguard ESCALATION: Alert for device {original.device_id} remains unacknowledged. "
            f"Risk: {original.risk_level.upper()}. Reason: {original.explanation}"
        )
        for recipient in secondary:
            _send_alert(
                device_id=original.device_id,
                risk_level=original.risk_level,
                forecast_status=original.forecast_status,
                confidence=original.confidence,
                explanation=original.explanation,
                phone_number=recipient.phone_number,
                message=message,
                client=client,
            )
        original.status = Alert.STATUS_ESCALATED
        original.escalated_at = timezone.now()
        original.save(update_fields=["status", "escalated_at"])
    return originals

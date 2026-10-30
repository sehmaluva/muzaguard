"""Queue flood warnings for human approval, then send bilingual SMS."""

from datetime import timedelta
import logging
import os

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.forecasting.decision import assess_flood_risk

from .africastalking_client import AfricasTalkingClient
from .models import Alert, AlertDelivery, AlertRecipient
from .phones import normalize_phone
from .twilio_client import TwilioClient
from .whatsapp_client import MetaWhatsAppClient

logger = logging.getLogger(__name__)


def get_sms_client():
    provider = getattr(settings, "SMS_PROVIDER", os.environ.get("SMS_PROVIDER", "")).lower()
    if provider == "twilio" or (provider != "africastalking" and getattr(settings, "TWILIO_ACCOUNT_SID", None)):
        return TwilioClient()
    return AfricasTalkingClient()


def get_whatsapp_client():
    return MetaWhatsAppClient()


def register_or_update_recipient(
    phone: str,
    source: str = AlertRecipient.REG_WEB,
    name: str = "",
    language: str = AlertRecipient.LANG_ENGLISH,
    channel: str = AlertRecipient.CHANNEL_SMS,
    village: str = "Chadereka Ward 1",
    role: str = AlertRecipient.ROLE_COMMUNITY,
) -> tuple[AlertRecipient, bool]:
    normalized = normalize_phone(phone)
    if not normalized:
        raise ValueError("A valid phone number is required.")

    default_name = name.strip() or ("Community Resident" if role == AlertRecipient.ROLE_COMMUNITY else "Alert Coordinator")
    recipient, created = AlertRecipient.objects.get_or_create(
        phone_number=normalized,
        defaults={
            "name": default_name,
            "role": role,
            "preferred_channel": channel,
            "preferred_language": language,
            "registered_via": source,
            "village": village or "Chadereka Ward 1",
            "is_active": True,
        },
    )
    if not created:
        recipient.is_active = True
        if name.strip():
            recipient.name = name.strip()
        if language in dict(AlertRecipient.LANG_CHOICES):
            recipient.preferred_language = language
        if channel in dict(AlertRecipient.CHANNEL_CHOICES):
            recipient.preferred_channel = channel
        if village:
            recipient.village = village
        recipient.save()
    return recipient, created


def deactivate_recipient(phone: str) -> bool:
    normalized = normalize_phone(phone)
    updated = AlertRecipient.objects.filter(phone_number=normalized).update(is_active=False)
    return updated > 0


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


def bilingual_warning(device_id: str, risk_level: str = Alert.RISK_HIGH, explanation: str = ""):
    """Generate separate English (default) and Shona emergency texts tailored to risk severity.

    End users receive direct, practical flood warnings with zero ML jargon.
    High-risk alerts sound urgent and clearly convey a life-safety emergency.
    """
    clean_risk = (risk_level or Alert.RISK_HIGH).lower()

    if clean_risk == Alert.RISK_HIGH:
        english = (
            f"EMERGENCY FLOOD ALERT: Extreme flood danger detected at station {device_id}! "
            "River levels have breached critical safety thresholds. "
            "IMMEDIATE EVACUATION REQUIRED: Move family and livestock to higher ground NOW. "
            "Do not attempt to cross flooded rivers or paths!"
        )
        shona = (
            f"YAMBIRO YENJODZI YE MAFASHAMO: Rwizi rwasvika pachikamu chinotyisa zvakanyanya pa {device_id}! "
            "Mvura yakazara zvisina mwero. "
            "BVAIPO PA RWIZI IZVIZVI: Takurirai mhuri nezvipfuyo kunzvimbo dzakakwirira nekukurumidza. "
            "Musamboyambuka nzizi kana makwara akafukidzwa nemvura!"
        )
    elif clean_risk == Alert.RISK_MODERATE:
        english = (
            f"FLOOD WARNING: River levels at station {device_id} are rising rapidly due to heavy rain. "
            "Prepare for possible flooding: Secure your homestead, keep children away from riverbanks, "
            "and prepare to move to higher ground if rain persists."
        )
        shona = (
            f"YAMBIRO YEMVURA: Mvura yemurwizi iri kukwira zvakanyanya pa {device_id} nekuda kwemvura iri kunaya. "
            "Garai makagadzirira: Chengetedzai midziyo nezvipfuyo, musatendere vana kuswedera pedyo nerwizi, "
            "uye garai makagadzirira kutamira kunzvimbo dzakakwirira."
        )
    else:
        english = (
            f"FLOOD ADVISORY: Noticeable water level increase recorded at station {device_id}. "
            "Conditions are currently manageable, but river flow is elevated. "
            "Stay alert, monitor water levels, and avoid crossing flooded low-lying bridges."
        )
        shona = (
            f"CHIZIVISO CHEMVURA: Mvura yati kurei zvishoma pa {device_id}. "
            "Parizvino hapana njodzi huru, asi rwizi rwuri kuyerera zvakanyanya. "
            "Rambai makacherechedza rwizi uye musayambuke mabhiriji akaderera."
        )

    return shona, english, english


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
    """Queue an alert event for a station flood breach.
    Creates exactly ONE Alert record representing the incident, regardless of recipient count.
    """
    assessment = assess_flood_risk(device_id)
    if assessment.risk_level != Alert.RISK_HIGH and assessment.risk_level != Alert.RISK_MODERATE:
        return []

    # If there is already an unapproved pending alert for this station, return it
    existing_pending = Alert.objects.filter(device_id=device_id, status=Alert.STATUS_PENDING).first()
    if existing_pending:
        return [existing_pending]

    recipients_count = AlertRecipient.objects.filter(is_active=True).count()
    if recipients_count == 0:
        raise NoActivePrimaryRecipients(
            "Flood threat detected, but no registered recipients are in the database."
        )

    reason = assessment.explanation.strip() or f"River water level safety threshold exceeded at station {device_id}."
    shona, english, default_msg = bilingual_warning(
        device_id,
        risk_level=assessment.risk_level,
        explanation=reason,
    )
    now = timezone.now()

    alert = Alert.objects.create(
        device_id=device_id,
        risk_level=assessment.risk_level,
        forecast_status=assessment.status,
        confidence=assessment.confidence,
        explanation=reason,
        message_sent=default_msg,
        message_shona=shona,
        message_english=english,
        channel=Alert.CHANNEL_SMS,
        recipient_phone="",
        status=Alert.STATUS_PENDING,
        breach_detected_at=now,
        queued_at=now,
        total_recipients=recipients_count,
        succeeded_count=0,
        failed_count=0,
    )

    # Queue initial delivery stubs for primary coordinators
    primary_recipients = AlertRecipient.objects.filter(role=AlertRecipient.ROLE_PRIMARY, is_active=True)
    for r in primary_recipients:
        AlertDelivery.objects.create(
            alert=alert,
            recipient_phone=r.phone_number,
            recipient_name=r.name,
            channel=r.preferred_channel if r.preferred_channel != "both" else "sms",
            language=r.preferred_language,
            message_text=shona if r.preferred_language == AlertRecipient.LANG_SHONA else english,
            status=AlertDelivery.STATUS_PENDING,
        )

    return [alert]


def approve_alert(
    alert_id: int,
    user,
    reason: str,
    broadcast: bool = True,
    message_english: str = None,
    message_shona: str = None,
) -> Alert:
    """Authorize and execute broadcast to all registered recipients under this single Alert."""
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ApprovalError("Say why this warning is being approved.")
    alert = get_object_or_404(Alert, pk=alert_id)
    if alert.status != Alert.STATUS_PENDING:
        if alert.status in (Alert.STATUS_SENT, Alert.STATUS_FAILED) and alert.approved_by == user:
            return alert
        raise ApprovalError("Only a queued warning can be approved.", status_code=409)

    now = timezone.now()
    alert.approval_reason = cleaned
    alert.approved_by = user
    alert.approved_at = now

    if message_english is not None and str(message_english).strip():
        alert.message_english = str(message_english).strip()
        alert.message_sent = alert.message_english
    if message_shona is not None and str(message_shona).strip():
        alert.message_shona = str(message_shona).strip()

    sms_client = get_sms_client()
    wa_client = None

    # Fetch recipients: if broadcast=True, send to all active community members & coordinators
    if broadcast:
        recipients = list(AlertRecipient.objects.filter(is_active=True).order_by("role", "name"))
    else:
        recipients = list(AlertRecipient.objects.filter(role=AlertRecipient.ROLE_PRIMARY, is_active=True))

    succeeded_count = 0
    failed_count = 0

    # Clear pending stubs for clean logging
    AlertDelivery.objects.filter(alert=alert, status=AlertDelivery.STATUS_PENDING).delete()

    for recipient in recipients:
        lang = recipient.preferred_language
        body = alert.message_shona if lang == AlertRecipient.LANG_SHONA and alert.message_shona else alert.message_english or alert.message_sent

        channels = []
        if recipient.preferred_channel in (AlertRecipient.CHANNEL_SMS, "both"):
            channels.append("sms")
        if recipient.preferred_channel in (AlertRecipient.CHANNEL_WHATSAPP, "both"):
            channels.append("whatsapp")
        if not channels:
            channels = ["sms"]

        for ch in channels:
            delivery_status = AlertDelivery.STATUS_FAILED
            msg_id = None
            err_msg = ""
            try:
                if ch == "whatsapp":
                    if wa_client is None:
                        wa_client = get_whatsapp_client()
                    res = wa_client.send_message(recipient.phone_number, body)
                    msg_id = res.get("sandbox_message_id") or res.get("id")
                    delivery_status = AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                    if not msg_id:
                        err_msg = str(res.get("error", "WhatsApp gateway returned error"))
                else:
                    res = sms_client.send_sms(recipient.phone_number, body)
                    msg_id = _message_id(res)
                    delivery_status = AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                    if not msg_id:
                        err_msg = "SMS gateway returned error or empty response"
            except Exception as e:
                logger.exception("Failed dispatch to %s via %s", recipient.phone_number, ch)
                delivery_status = AlertDelivery.STATUS_FAILED
                from .sanitizer import sanitize_error
                err_msg = sanitize_error(str(e))

            if delivery_status == AlertDelivery.STATUS_SENT:
                succeeded_count += 1
            else:
                failed_count += 1

            AlertDelivery.objects.create(
                alert=alert,
                recipient_phone=recipient.phone_number,
                recipient_name=recipient.name,
                channel=ch,
                language=lang,
                message_text=body,
                status=delivery_status,
                sandbox_message_id=msg_id,
                error_message=err_msg,
                sent_at=now if delivery_status == AlertDelivery.STATUS_SENT else None,
            )

    alert.total_recipients = len(recipients)
    alert.succeeded_count = succeeded_count
    alert.failed_count = failed_count
    alert.status = Alert.STATUS_SENT if succeeded_count > 0 else Alert.STATUS_FAILED
    alert.sent_at = now
    alert.save()

    return alert


def retry_failed_deliveries(alert_id: int, user) -> tuple[int, int]:
    """Retry delivering to recipients that failed in a previous broadcast."""
    alert = get_object_or_404(Alert, pk=alert_id)
    failed_deliveries = list(AlertDelivery.objects.filter(alert=alert, status=AlertDelivery.STATUS_FAILED))
    if not failed_deliveries:
        return 0, 0

    sms_client = get_sms_client()
    wa_client = None
    now = timezone.now()
    retried_success = 0
    retried_fail = 0

    for d in failed_deliveries:
        msg_id = None
        err_msg = ""
        try:
            if d.channel == "whatsapp":
                if wa_client is None:
                    wa_client = get_whatsapp_client()
                res = wa_client.send_message(d.recipient_phone, d.message_text)
                msg_id = res.get("sandbox_message_id") or res.get("id")
                new_status = AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                if not msg_id:
                    err_msg = str(res.get("error", "WhatsApp gateway returned error"))
            else:
                res = sms_client.send_sms(d.recipient_phone, d.message_text)
                msg_id = _message_id(res)
                new_status = AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                if not msg_id:
                    err_msg = "SMS gateway failed"
        except Exception as e:
            new_status = AlertDelivery.STATUS_FAILED
            from .sanitizer import sanitize_error
            err_msg = sanitize_error(str(e))

        if new_status == AlertDelivery.STATUS_SENT:
            retried_success += 1
            d.status = AlertDelivery.STATUS_SENT
            d.sandbox_message_id = msg_id
            d.sent_at = now
            d.error_message = ""
        else:
            retried_fail += 1
            d.error_message = err_msg or d.error_message

        d.save()

    alert.succeeded_count = alert.deliveries.filter(status=AlertDelivery.STATUS_SENT).count()
    alert.failed_count = alert.deliveries.filter(status=AlertDelivery.STATUS_FAILED).count()
    alert.save(update_fields=["succeeded_count", "failed_count"])

    return retried_success, retried_fail


def reject_alert(alert_id: int, user, reason: str) -> Alert:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ApprovalError("Say why this warning is being rejected.")
    alert = get_object_or_404(Alert, pk=alert_id)
    if alert.status != Alert.STATUS_PENDING:
        if alert.status == Alert.STATUS_REJECTED and alert.approved_by == user:
            return alert
        raise ApprovalError("Only a queued warning can be rejected.", status_code=409)
    alert.status = Alert.STATUS_REJECTED
    alert.approval_reason = cleaned
    alert.approved_by = user
    alert.rejected_at = timezone.now()
    alert.save()

    companion_alerts = Alert.objects.filter(
        device_id=alert.device_id,
        status=Alert.STATUS_PENDING,
    ).exclude(pk=alert.pk)
    for companion in companion_alerts:
        companion.status = Alert.STATUS_REJECTED
        companion.approval_reason = cleaned
        companion.approved_by = user
        companion.rejected_at = alert.rejected_at
        companion.save()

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

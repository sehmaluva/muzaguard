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
    provider = getattr(
        settings, "SMS_PROVIDER", os.environ.get("SMS_PROVIDER", "")
    ).lower()
    if provider == "twilio" or (
        provider != "africastalking" and getattr(settings, "TWILIO_ACCOUNT_SID", None)
    ):
        return TwilioClient()
    return AfricasTalkingClient()


def get_whatsapp_client():
    return MetaWhatsAppClient()


def twilio_is_configured() -> bool:
    return bool(
        getattr(settings, "TWILIO_ACCOUNT_SID", "")
        and getattr(settings, "TWILIO_AUTH_TOKEN", "")
        and (
            getattr(settings, "TWILIO_FROM_NUMBER", "")
            or getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")
        )
    )


def get_twilio_client():
    return TwilioClient()


def public_sms_channels() -> list[str]:
    """Delivery channel codes, primary first. ``sms`` is Africa's Talking."""

    from .models import SmsChannelSettings

    row = SmsChannelSettings.load()
    primary = row.primary_provider
    if primary not in (
        SmsChannelSettings.PRIMARY_TWILIO,
        SmsChannelSettings.PRIMARY_AFRICASTALKING,
    ):
        primary = SmsChannelSettings.PRIMARY_AFRICASTALKING
    names = [primary]
    if row.secondary_enabled:
        names.append(
            SmsChannelSettings.PRIMARY_AFRICASTALKING
            if primary == SmsChannelSettings.PRIMARY_TWILIO
            else SmsChannelSettings.PRIMARY_TWILIO
        )
    return [
        "twilio" if name == SmsChannelSettings.PRIMARY_TWILIO else "sms"
        for name in names
    ]


def channels_for_recipient(recipient) -> list[str]:
    pref = recipient.preferred_channel or AlertRecipient.CHANNEL_SMS
    channels: list[str] = []
    if pref in (AlertRecipient.CHANNEL_SMS, "both"):
        channels.extend(public_sms_channels())
    if pref in (AlertRecipient.CHANNEL_WHATSAPP, "both"):
        channels.append("whatsapp")
    if not channels:
        channels.extend(public_sms_channels() or ["sms"])
    return channels


def send_named_sms(channel: str, phone: str, body: str) -> tuple[str | None, str]:
    from .sanitizer import sanitize_error

    try:
        if channel == "twilio":
            if not twilio_is_configured():
                return (
                    None,
                    "Twilio is selected but its account, token, and sender are not set.",
                )
            response = get_twilio_client().send_sms(phone, body)
        else:
            response = get_sms_client().send_sms(phone, body)
        message_id = _message_id(response)
        if not message_id:
            return None, "The SMS provider returned no acceptance id."
        return str(message_id), ""
    except Exception as exc:
        return None, sanitize_error(str(exc))[:500]


_MISSING = object()


def recipients_for_broadcast(role: str | None = None, ward: str | None = None):
    """Active recipients who finished registration. Incomplete rows are excluded.

    ``ward`` limits the query to that ward. Callers that send a warning pass
    the station's ward. A missing ward is not treated as every ward.
    """

    filters = {
        "is_active": True,
        "registration_status": AlertRecipient.STATUS_COMPLETE,
    }
    if role:
        filters["role"] = role
    if ward is not None:
        filters["ward"] = ward
    return AlertRecipient.objects.filter(**filters)


def station_alert_scope(device_id: str) -> tuple[str, str]:
    """Return ``(ward, block_reason)``. A block reason means nobody is messaged."""

    from apps.monitoring.models import MonitoringNode

    from apps.alerts.site import effective_real_ward

    node = MonitoringNode.objects.filter(device_id=device_id).first()
    if node is None:
        return "", "No station record exists for this device, so nobody was messaged."
    if node.is_simulated:
        return "", "This station is simulated, so the warning was not sent by SMS."
    return effective_real_ward(node.ward)


def station_is_simulated(device_id: str) -> bool:
    from apps.monitoring.models import MonitoringNode

    node = (
        MonitoringNode.objects.filter(device_id=device_id).only("is_simulated").first()
    )
    return bool(node and node.is_simulated)


def recipients_for_station(device_id: str, role: str | None = None):
    ward, block = station_alert_scope(device_id)
    if block:
        return AlertRecipient.objects.none(), block
    return recipients_for_broadcast(role=role, ward=ward), ""


def register_or_update_recipient(
    phone: str,
    source: str = _MISSING,
    name: str = "",
    language: str = _MISSING,
    channel: str = _MISSING,
    village: str = _MISSING,
    role: str = _MISSING,
) -> tuple[AlertRecipient, bool]:
    normalized = normalize_phone(phone)
    if not normalized:
        raise ValueError("A valid phone number is required.")

    chosen_role = role if role is not _MISSING else AlertRecipient.ROLE_COMMUNITY
    chosen_language = (
        language if language is not _MISSING else AlertRecipient.LANG_ENGLISH
    )
    chosen_channel = channel if channel is not _MISSING else AlertRecipient.CHANNEL_SMS
    chosen_source = source if source is not _MISSING else AlertRecipient.REG_WEB
    chosen_village = village if village is not _MISSING else "Chadereka Ward 1"
    default_name = name.strip() or (
        "Community Resident"
        if chosen_role == AlertRecipient.ROLE_COMMUNITY
        else "Alert Coordinator"
    )
    recipient = AlertRecipient.objects.filter(phone_number=normalized).first()
    created = recipient is None
    if created:
        recipient = AlertRecipient(
            name=default_name,
            role=chosen_role,
            preferred_channel=chosen_channel,
            preferred_language=(
                chosen_language
                if chosen_language in dict(AlertRecipient.LANG_CHOICES)
                else AlertRecipient.LANG_ENGLISH
            ),
            registered_via=chosen_source,
            village=chosen_village or "Chadereka Ward 1",
            is_active=True,
            registration_status=AlertRecipient.STATUS_COMPLETE,
            registration_step=AlertRecipient.STEP_DONE,
            ward="ward_1",
        )
        recipient.set_phone(normalized)
        recipient.save()
        return recipient, True

    recipient.is_active = True
    if name.strip():
        recipient.name = name.strip()
    if language is not _MISSING and language in dict(AlertRecipient.LANG_CHOICES):
        recipient.preferred_language = language
    if channel is not _MISSING and channel in dict(AlertRecipient.CHANNEL_CHOICES):
        recipient.preferred_channel = channel
    if village is not _MISSING and village:
        recipient.village = village
    if role is not _MISSING and role in dict(AlertRecipient.ROLE_CHOICES):
        recipient.role = role
    recipient.save()
    return recipient, created


def deactivate_recipient(phone: str) -> bool:
    normalized = normalize_phone(phone)
    updated = AlertRecipient.objects.filter(phone_number=normalized).update(
        is_active=False
    )
    return updated > 0


class NoActivePrimaryRecipients(Exception):
    """Raised when a high-risk alert has nobody configured to receive it."""


class ApprovalError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _provider_accepted_at(response):
    """Time the provider accepted the message.

    Uses a timestamp on the provider payload when one is present. Otherwise
    this is the time the successful response was received, which is after
    ``Alert.approved_at`` so approval-to-acceptance latency can be measured.
    """

    from django.utils.dateparse import parse_datetime

    if isinstance(response, dict):
        for key in ("date_created", "dateCreated", "accepted_at", "timestamp"):
            raw = response.get(key)
            if raw is None or raw == "":
                continue
            if hasattr(raw, "isoformat"):
                parsed = raw
            else:
                parsed = parse_datetime(str(raw))
            if parsed is None:
                continue
            if timezone.is_naive(parsed):
                parsed = timezone.make_aware(parsed, timezone.utc)
            return parsed
    return timezone.now()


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


def bilingual_warning(
    device_id: str, risk_level: str = Alert.RISK_HIGH, explanation: str = ""
):
    """Generate separate English (default) and Shona emergency texts tailored to risk severity.

    End users receive direct, practical flood warnings with zero ML jargon.
    High-risk alerts sound urgent and clearly convey a life-safety emergency.
    """
    clean_risk = (risk_level or Alert.RISK_HIGH).lower()
    if clean_risk == Alert.RISK_EMERGENCY:
        clean_risk = Alert.RISK_HIGH
    elif clean_risk == Alert.RISK_WARNING:
        clean_risk = Alert.RISK_MODERATE
    elif clean_risk == Alert.RISK_WATCH:
        clean_risk = Alert.RISK_LOW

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
            "Takurai mhuri nezvipfuyo muende kunzvimbo dzakakwirira nekukurumidza. "
            "Musamboyambuka nzizi kana makwara akafukidzwa nemvura!"
        )
    elif clean_risk == Alert.RISK_MODERATE:
        english = (
            f"FLOOD WARNING: River levels at station {device_id} are rising. "
            "Prepare for possible flooding: Secure your homestead, keep children away from riverbanks, "
            "and prepare to move to higher ground if the river keeps rising."
        )
        shona = (
            f"YAMBIRO YEMVURA: Mvura yerwizi iri kukwira pa {device_id}. "
            "Garai makagadzirira: Chengetedzai midziyo nezvipfuyo, musatendere vana kuswedera pedyo nerwizi, "
            "uye garai makagadzirira kutamira kunzvimbo dzakakwirira kana rwizi rwuri kuramba rwuchikwira."
        )
    else:
        english = (
            f"FLOOD ADVISORY: Noticeable water level increase recorded at station {device_id}. "
            "Conditions are currently manageable, but river flow is elevated. "
            "Stay alert, monitor water levels, and avoid crossing flooded low-lying bridges."
        )
        shona = (
            f"CHIZIVISO CHEMVURA: Mvura yati kwirei zvishoma pa {device_id}. "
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
        logger.exception("Failed to send alert SMS")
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


def _event_already_open(
    device_id: str, current_assessment_id: int | None = None
) -> bool:
    """True when this rise already has an alert and the river has not returned to normal."""

    from apps.forecasting.models import RiskAssessment

    latest = (
        Alert.objects.filter(device_id=device_id).order_by("-created_at", "-pk").first()
    )
    if latest is None:
        return False
    if latest.status == Alert.STATUS_PENDING:
        return True
    cleared = RiskAssessment.objects.filter(
        device_id=device_id,
        created_at__gt=latest.created_at,
        risk_level__in=("normal", "low"),
    )
    if current_assessment_id:
        cleared = cleared.exclude(pk=current_assessment_id)
    return not cleared.exists()


_LEVEL_RANK = {
    "normal": 0,
    "low": 0,
    "": 0,
    "watch": 1,
    "moderate": 2,
    "warning": 2,
    "high": 3,
    "emergency": 3,
}


def _canonical_level(risk_level: str) -> str:
    cleaned = (risk_level or "").lower()
    if cleaned in (Alert.RISK_HIGH, Alert.RISK_EMERGENCY):
        return Alert.RISK_EMERGENCY
    if cleaned in (Alert.RISK_MODERATE, Alert.RISK_WARNING):
        return Alert.RISK_WARNING
    if cleaned == Alert.RISK_WATCH:
        return Alert.RISK_WATCH
    return Alert.RISK_NORMAL


def clear_station(device_id: str, user=None):
    from .models import StationClearance

    return StationClearance.objects.create(device_id=device_id, cleared_by=user)


def _clearance_blocks(device_id: str, assessment) -> bool:
    from .models import StationClearance
    from apps.forecasting.models import RiskAssessment

    reset = (
        StationClearance.objects.filter(device_id=device_id).order_by("-cleared_at", "-pk").first()
    )
    if reset is None:
        return False
    released = RiskAssessment.objects.filter(
        device_id=device_id,
        created_at__gt=reset.cleared_at,
        risk_level__in=(Alert.RISK_NORMAL, Alert.RISK_LOW, ""),
    )
    if getattr(assessment, "pk", None):
        released = released.exclude(pk=assessment.pk)
    return not released.exists()


def _cooldown_allows(device_id: str, level: str) -> bool:
    minutes = float(getattr(settings, "ALERT_COOLDOWN_MINUTES", 30))
    latest = (
        Alert.objects.filter(device_id=device_id)
        .exclude(status=Alert.STATUS_REJECTED)
        .order_by("-created_at", "-pk")
        .first()
    )
    if latest is None:
        return True
    if _LEVEL_RANK.get(level, 0) > _LEVEL_RANK.get((latest.risk_level or "").lower(), 0):
        return True
    return timezone.now() - latest.created_at >= timedelta(minutes=minutes)


def dispatch_automatic_alert(assessment, *, require_recipients: bool = False) -> list[Alert]:
    """Send one SMS wave for Watch, Warning, or Emergency. Normal does not send.

    A 30-minute cooldown applies per station unless the level is higher than
    the last message. All Clear holds messages until a later normal reading.
    """

    level = _canonical_level(getattr(assessment, "risk_level", ""))
    if level == Alert.RISK_NORMAL:
        return []
    device_id = assessment.device_id
    if station_is_simulated(device_id):
        return []
    if _clearance_blocks(device_id, assessment):
        logger.info("All clear is holding alerts for %s.", device_id)
        return []
    if not _cooldown_allows(device_id, level):
        logger.info("Alert cooldown is holding %s at %s.", device_id, level)
        return []

    scoped_recipients, block = recipients_for_station(device_id)
    recipients = [] if block else list(scoped_recipients.order_by("role", "name"))
    if require_recipients and not recipients:
        raise NoActivePrimaryRecipients(
            block or "No registered resident is subscribed for this station."
        )
    if block or not recipients:
        logger.info("No SMS for %s: %s", device_id, block or "no registered residents")
        return []

    reason = (assessment.explanation or "").strip() or f"Station {device_id} is at {level}."
    shona, english, default_msg = bilingual_warning(device_id, risk_level=level, explanation=reason)
    now = timezone.now()
    reading = getattr(assessment, "reading", None)
    alert = Alert.objects.create(
        device_id=device_id,
        risk_level=level,
        forecast_status=Alert.FORECAST_RATE,
        confidence=getattr(assessment, "confidence", None),
        explanation=reason,
        message_sent=default_msg,
        message_shona=shona,
        message_english=english,
        channel=Alert.CHANNEL_SMS,
        recipient_phone="",
        status=Alert.STATUS_SENT,
        reading=reading if getattr(reading, "pk", None) else None,
        assessment=assessment if getattr(assessment, "pk", None) else None,
        reading_received_at=getattr(assessment, "reading_received_at", None),
        assessment_created_at=getattr(assessment, "created_at", None),
        breach_detected_at=getattr(assessment, "reading_received_at", None) or now,
        queued_at=now,
        approved_at=now,
        sent_at=now,
        total_recipients=len(recipients),
        attention_status="",
    )
    succeeded = 0
    failed = 0
    for recipient in recipients:
        body = (
            shona
            if recipient.preferred_language == AlertRecipient.LANG_SHONA and shona
            else english
        )
        for channel in channels_for_recipient(recipient):
            if channel == "whatsapp":
                try:
                    result = get_whatsapp_client().send_message(recipient.phone_number, body)
                    message_id = _message_id(result)
                    error = "" if message_id else "WhatsApp did not accept the message."
                except Exception as exc:
                    from .sanitizer import sanitize_error

                    message_id = None
                    error = sanitize_error(str(exc))[:500]
            else:
                message_id, error = send_named_sms(channel, recipient.phone_number, body)
            delivery_status = AlertDelivery.STATUS_SENT if message_id else AlertDelivery.STATUS_FAILED
            if delivery_status == AlertDelivery.STATUS_SENT:
                succeeded += 1
            else:
                failed += 1
                if error:
                    logger.warning("SMS to a resident was not accepted: %s", error)
            AlertDelivery.objects.create(
                alert=alert,
                recipient_phone=recipient.phone_number,
                recipient_name=recipient.name,
                channel=channel if channel != "twilio" else Alert.CHANNEL_SMS,
                language=recipient.preferred_language,
                message_text=body,
                status=delivery_status,
                sandbox_message_id=message_id or "",
                error_message=error or "",
                sent_at=timezone.now() if message_id else None,
                accepted_at=timezone.now() if message_id else None,
            )
    alert.succeeded_count = succeeded
    alert.failed_count = failed
    alert.status = Alert.STATUS_SENT if succeeded else Alert.STATUS_FAILED
    alert.save(update_fields=["succeeded_count", "failed_count", "status"])
    return [alert]


def queue_pending_alert_for_assessment(
    assessment, *, require_recipients: bool = False
) -> list[Alert]:
    """Send the automatic resident SMS for this assessment. Approval is not required."""

    return dispatch_automatic_alert(assessment, require_recipients=require_recipients)


def trigger_alert_for_device(device_id: str) -> list[Alert]:
    """Send the current automatic alert when the three-check level is above normal."""

    from apps.forecasting.recording import persist_assessment
    from apps.sensors.models import SensorReading

    if station_is_simulated(device_id):
        return []
    assessment = assess_flood_risk(device_id)
    if _canonical_level(assessment.risk_level) == Alert.RISK_NORMAL:
        return []
    reading = (
        SensorReading.objects.filter(device_id=device_id)
        .order_by("-recorded_at", "-created_at", "-pk")
        .first()
    )
    record = persist_assessment(device_id, assessment, reading)
    return queue_pending_alert_for_assessment(record, require_recipients=True)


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
    if alert.status == Alert.STATUS_PENDING:
        scoped_role = None if broadcast else AlertRecipient.ROLE_PRIMARY
        scoped_recipients, block = recipients_for_station(
            alert.device_id, role=scoped_role
        )
        if block:
            raise ApprovalError(block)
        if not scoped_recipients.exists():
            raise ApprovalError(
                "No registered recipient in this station's ward is subscribed. "
                "Other wards were not messaged."
            )
    if alert.status != Alert.STATUS_PENDING:
        if (
            alert.status in (Alert.STATUS_SENT, Alert.STATUS_FAILED)
            and alert.approved_by == user
        ):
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

    wa_client = None

    # Fetch recipients: if broadcast=True, send to all active community members & coordinators
    if broadcast:
        recipients = list(
            recipients_for_station(alert.device_id)[0].order_by("role", "name")
        )
    else:
        recipients = list(
            recipients_for_station(alert.device_id, role=AlertRecipient.ROLE_PRIMARY)[
                0
            ].order_by("role", "name")
        )

    succeeded_count = 0
    failed_count = 0

    # Clear pending stubs for clean logging
    AlertDelivery.objects.filter(
        alert=alert, status=AlertDelivery.STATUS_PENDING
    ).delete()

    for recipient in recipients:
        lang = recipient.preferred_language
        body = (
            alert.message_shona
            if lang == AlertRecipient.LANG_SHONA and alert.message_shona
            else alert.message_english or alert.message_sent
        )

        channels = channels_for_recipient(recipient)

        for ch in channels:
            delivery_status = AlertDelivery.STATUS_FAILED
            msg_id = None
            err_msg = ""
            res = None
            try:
                if ch == "whatsapp":
                    if wa_client is None:
                        wa_client = get_whatsapp_client()
                    res = wa_client.send_message(recipient.phone_number, body)
                    msg_id = res.get("sandbox_message_id") or res.get("id")
                    delivery_status = (
                        AlertDelivery.STATUS_SENT
                        if msg_id
                        else AlertDelivery.STATUS_FAILED
                    )
                    if not msg_id:
                        err_msg = str(
                            res.get("error", "WhatsApp gateway returned error")
                        )
                else:
                    msg_id, err_msg = send_named_sms(ch, recipient.phone_number, body)
                    delivery_status = (
                        AlertDelivery.STATUS_SENT
                        if msg_id
                        else AlertDelivery.STATUS_FAILED
                    )
                    res = {"sandbox_message_id": msg_id} if msg_id else {}
            except Exception as e:
                logger.exception("Failed dispatch via %s", ch)
                delivery_status = AlertDelivery.STATUS_FAILED
                from .sanitizer import sanitize_error

                err_msg = sanitize_error(str(e))

            accepted_at = None
            if delivery_status == AlertDelivery.STATUS_SENT:
                succeeded_count += 1
                accepted_at = _provider_accepted_at(res)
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
                sent_at=accepted_at,
                accepted_at=accepted_at,
            )

    from apps.alerts.attention import close_attention

    close_attention(alert)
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
    failed_deliveries = list(
        AlertDelivery.objects.filter(alert=alert, status=AlertDelivery.STATUS_FAILED)
    )
    if not failed_deliveries:
        return 0, 0

    wa_client = None
    now = timezone.now()
    retried_success = 0
    retried_fail = 0

    for d in failed_deliveries:
        msg_id = None
        err_msg = ""
        res = {}
        try:
            if d.channel == "whatsapp":
                if wa_client is None:
                    wa_client = get_whatsapp_client()
                res = wa_client.send_message(d.recipient_phone, d.message_text)
                msg_id = res.get("sandbox_message_id") or res.get("id")
                new_status = (
                    AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                )
                if not msg_id:
                    err_msg = str(res.get("error", "WhatsApp gateway returned error"))
            else:
                msg_id, err_msg = send_named_sms(
                    d.channel or "sms", d.recipient_phone, d.message_text
                )
                new_status = (
                    AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                )
                res = {"sandbox_message_id": msg_id} if msg_id else {}
        except Exception as e:
            new_status = AlertDelivery.STATUS_FAILED
            from .sanitizer import sanitize_error

            err_msg = sanitize_error(str(e))

        if new_status == AlertDelivery.STATUS_SENT:
            retried_success += 1
            accepted_at = _provider_accepted_at(res) if msg_id else now
            d.status = AlertDelivery.STATUS_SENT
            d.sandbox_message_id = msg_id
            d.sent_at = accepted_at
            d.accepted_at = accepted_at
            d.error_message = ""
        else:
            retried_fail += 1
            d.error_message = err_msg or d.error_message

        d.save()

    alert.succeeded_count = alert.deliveries.filter(
        status=AlertDelivery.STATUS_SENT
    ).count()
    alert.failed_count = alert.deliveries.filter(
        status=AlertDelivery.STATUS_FAILED
    ).count()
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
    from apps.alerts.attention import close_attention

    close_attention(alert)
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
        close_attention(companion)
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
    client = get_sms_client()
    for original in originals:
        secondary, _block = recipients_for_station(
            original.device_id, role=AlertRecipient.ROLE_SECONDARY
        )
        message = (
            f"MuzaGuard ESCALATION: Alert for device {original.device_id} remains unacknowledged. "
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

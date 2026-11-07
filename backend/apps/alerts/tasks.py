import logging
from celery import shared_task
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Alert, AlertDelivery, AlertRecipient
from .services import _message_id, get_sms_client, get_whatsapp_client, recipients_for_station

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=2, default_retry_delay=30)
def deliver_duty_notice(self, alert_id: int, version: int):
    from apps.alerts.attention import send_staff_notice

    return send_staff_notice(alert_id, version, "duty")


@shared_task(bind=True, max_retries=2, default_retry_delay=30)
def run_backup_escalation(self, alert_id: int, version: int):
    from apps.alerts.attention import send_staff_notice

    return send_staff_notice(alert_id, version, "backup")


@shared_task(bind=True, max_retries=3, default_retry_delay=5)
def execute_alert_broadcast_task(
    self,
    alert_id: int,
    user_id: int | None = None,
    broadcast: bool = True,
):
    """Asynchronous Celery task to execute multi-channel warning dispatches in the background."""
    logger.info("Starting background broadcast task for Alert #%s", alert_id)
    alert = get_object_or_404(Alert, pk=alert_id)
    if broadcast:
        recipients, block = recipients_for_station(alert.device_id)
    else:
        recipients, block = recipients_for_station(alert.device_id, role=AlertRecipient.ROLE_PRIMARY)
    if block:
        logger.info(
            "Broadcast for alert %s was not sent because the station has no ward or is simulated.",
            alert_id,
        )
        return {
            "alert_id": alert.id,
            "succeeded_count": 0,
            "failed_count": 0,
            "total_recipients": 0,
        }
    recipients = list(recipients.order_by("role", "name"))

    if user_id and not alert.approved_by_id:
        User = get_user_model()
        user = User.objects.filter(pk=user_id).first()
        if user:
            alert.approved_by = user

    now = timezone.now()
    if not alert.approved_at:
        alert.approved_at = now

    sms_client = get_sms_client()
    wa_client = None

    succeeded_count = 0
    failed_count = 0

    # Clear pending stubs for clean logging
    AlertDelivery.objects.filter(alert=alert, status=AlertDelivery.STATUS_PENDING).delete()

    for recipient in recipients:
        lang = recipient.preferred_language
        body = (
            alert.message_shona
            if lang == AlertRecipient.LANG_SHONA and alert.message_shona
            else alert.message_english or alert.message_sent
        )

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
                    delivery_status = (
                        AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                    )
                    if not msg_id:
                        err_msg = str(res.get("error", "WhatsApp gateway returned error"))
                else:
                    res = sms_client.send_sms(recipient.phone_number, body)
                    msg_id = _message_id(res)
                    delivery_status = (
                        AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                    )
                    if not msg_id:
                        err_msg = "SMS gateway returned error or empty response"
            except Exception as e:
                logger.exception("Failed dispatch via %s", ch)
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

    logger.info(
        "Finished broadcast task for Alert #%s: %s delivered, %s failed across %s recipients",
        alert.id,
        succeeded_count,
        failed_count,
        len(recipients),
    )
    return {
        "alert_id": alert.id,
        "succeeded_count": succeeded_count,
        "failed_count": failed_count,
        "total_recipients": len(recipients),
    }


@shared_task(bind=True, max_retries=3, default_retry_delay=5)
def retry_failed_deliveries_task(self, alert_id: int):
    """Asynchronous Celery task to retry failed deliveries for an alert."""
    logger.info("Starting background retry task for Alert #%s", alert_id)
    alert = get_object_or_404(Alert, pk=alert_id)
    failed_deliveries = list(
        AlertDelivery.objects.filter(alert=alert, status=AlertDelivery.STATUS_FAILED)
    )
    if not failed_deliveries:
        return {"retried_success": 0, "retried_fail": 0}

    sms_client = get_sms_client()
    wa_client = None
    now = timezone.now()

    retried_success = 0
    retried_fail = 0

    for delivery in failed_deliveries:
        ch = delivery.channel
        body = delivery.message_text or alert.message_english or alert.message_sent
        phone = delivery.recipient_phone

        new_status = AlertDelivery.STATUS_FAILED
        msg_id = None
        err_msg = ""
        try:
            if ch == "whatsapp":
                if wa_client is None:
                    wa_client = get_whatsapp_client()
                res = wa_client.send_message(phone, body)
                msg_id = res.get("sandbox_message_id") or res.get("id")
                new_status = (
                    AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                )
                if not msg_id:
                    err_msg = str(res.get("error", "WhatsApp gateway returned error"))
            else:
                res = sms_client.send_sms(phone, body)
                msg_id = _message_id(res)
                new_status = (
                    AlertDelivery.STATUS_SENT if msg_id else AlertDelivery.STATUS_FAILED
                )
                if not msg_id:
                    err_msg = "SMS gateway returned error or empty response"
        except Exception as e:
            logger.exception("Retry failed via %s", ch)
            new_status = AlertDelivery.STATUS_FAILED
            from .sanitizer import sanitize_error
            err_msg = sanitize_error(str(e))

        if new_status == AlertDelivery.STATUS_SENT:
            retried_success += 1
            delivery.status = AlertDelivery.STATUS_SENT
            delivery.sandbox_message_id = msg_id
            delivery.error_message = ""
            delivery.sent_at = now
            delivery.save(update_fields=["status", "sandbox_message_id", "error_message", "sent_at"])
        else:
            retried_fail += 1
            delivery.error_message = err_msg
            delivery.save(update_fields=["error_message"])

    # Update summary counts on the parent alert
    alert.succeeded_count = AlertDelivery.objects.filter(
        alert=alert, status=AlertDelivery.STATUS_SENT
    ).count()
    alert.failed_count = AlertDelivery.objects.filter(
        alert=alert, status=AlertDelivery.STATUS_FAILED
    ).count()
    if alert.succeeded_count > 0:
        alert.status = Alert.STATUS_SENT
    alert.save(update_fields=["succeeded_count", "failed_count", "status"])

    logger.info(
        "Finished retry task for Alert #%s: %s succeeded, %s still failed",
        alert.id,
        retried_success,
        retried_fail,
    )
    return {"retried_success": retried_success, "retried_fail": retried_fail}

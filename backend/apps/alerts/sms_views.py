"""Inbound SMS Webhook for user registration, opt-out, and flood indicator reporting."""

import logging
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alerts.models import AlertRecipient
from apps.alerts.phones import normalize_phone
from apps.alerts.services import (
    deactivate_recipient,
    get_sms_client,
    register_or_update_recipient,
)
from apps.iks.models import IksReport
from apps.iks.services import confirmation as iks_confirmation, create_report, find_indicator

logger = logging.getLogger(__name__)


class IncomingSmsWebhookView(APIView):
    """Receive and parse incoming SMS from Africa's Talking or Twilio."""

    authentication_classes = []
    permission_classes = []

    def post(self, request):
        data = request.data
        # Support Africa's Talking ('from', 'text') and Twilio ('From', 'Body') payloads
        raw_phone = str(
            data.get("from")
            or data.get("phoneNumber")
            or data.get("From")
            or ""
        ).strip()
        raw_text = str(
            data.get("text")
            or data.get("Body")
            or data.get("body")
            or ""
        ).strip()

        if not raw_phone:
            return Response(
                {"detail": "Missing sender phone number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        phone = normalize_phone(raw_phone)
        tokens = raw_text.split()
        first_token = tokens[0].upper() if tokens else ""

        reply_message = ""
        action = "none"

        # 1. Registration keywords
        if first_token in ("REGISTER", "JOIN", "NYORESA", "START", "SIGNUP"):
            action = "register"
            lang = AlertRecipient.LANG_BOTH
            upper_text = raw_text.upper()
            if "SHONA" in upper_text or "SN" in upper_text:
                lang = AlertRecipient.LANG_SHONA
                reply_message = (
                    "Muzaguard: Nhamba yenyu yanyoreswa kugamuchira yambiro dze mafashamo "
                    "muChadereka Ward 1. Tumirai STOP kurega."
                )
            elif "ENGLISH" in upper_text or "EN" in upper_text:
                lang = AlertRecipient.LANG_ENGLISH
                reply_message = (
                    "Muzaguard: Your phone number is registered for flood warnings in "
                    "Chadereka Ward 1. Reply STOP to cancel."
                )
            else:
                reply_message = (
                    "Muzaguard: Nhamba yenyu yanyoreswa kugamuchira yambiro dze mafashamo "
                    "muChadereka Ward 1. / Registered for flood alerts. Reply STOP to cancel."
                )

            register_or_update_recipient(
                phone=phone,
                source=AlertRecipient.REG_SMS,
                language=lang,
                channel=AlertRecipient.CHANNEL_SMS,
            )

        # 2. Opt-out / Unsubscribe keywords
        elif first_token in ("STOP", "UNREGISTER", "KANZURA", "QUIT", "CANCEL"):
            action = "unregister"
            deactivate_recipient(phone)
            reply_message = (
                "Muzaguard: Nhamba yenyu yadzimwa kubva muyambiro dze mafashamo. "
                "Tumirai REGISTER kunyoresa zvakare. / Unsubscribed. Reply REGISTER to rejoin."
            )

        # 3. Help keywords
        elif first_token in ("HELP", "RUBATSIRO", "INFO"):
            action = "help"
            reply_message = (
                "Muzaguard: Tumirai REGISTER kunyoresa yambiro, STOP kurega, "
                "kana REPORT [chiratidzo] [1-5] kupa chirevo chemvura."
            )

        # 4. Flood sign reporting via SMS (e.g. REPORT river_muddy 4, or river_muddy 5)
        else:
            report_tokens = tokens[1:] if first_token == "REPORT" and len(tokens) > 1 else tokens
            indicator = find_indicator(report_tokens[0]) if report_tokens else None
            confidence = 3
            if indicator and len(report_tokens) >= 2:
                try:
                    conf_val = int(report_tokens[1])
                    if 1 <= conf_val <= 5:
                        confidence = conf_val
                except ValueError:
                    pass

            if indicator:
                action = "report"
                create_report(
                    indicator=indicator,
                    source=IksReport.SOURCE_USSD,
                    confidence=confidence,
                    phone=phone,
                    raw_message=raw_text,
                    notes="Reported via inbound SMS",
                )
                reply_message = iks_confirmation(indicator, confidence)
            else:
                action = "fallback"
                reply_message = (
                    "Muzaguard Chadereka Ward 1: Tumirai REGISTER kunyoresa yambiro, "
                    "STOP kurega, kana HELP kuona mirayiro. / Send REGISTER to join or HELP for info."
                )

        # Send automated SMS response back to user
        sms_client = get_sms_client()
        try:
            sms_client.send_sms(phone, reply_message)
        except Exception:
            logger.exception("Failed sending reply SMS to %s", phone)

        # Return response (support Twilio TwiML format if requested by header or standard JSON)
        accept_header = request.headers.get("Accept", "")
        if "text/xml" in accept_header or "application/xml" in accept_header:
            twiml = f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{reply_message}</Message></Response>'
            from django.http import HttpResponse

            return HttpResponse(twiml, content_type="text/xml; charset=utf-8")

        return Response(
            {
                "status": "processed",
                "action": action,
                "phone": phone,
                "reply": reply_message,
            },
            status=status.HTTP_200_OK,
        )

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
from apps.core.onboarding import sms_registration_parts
from apps.iks.models import IksReport
from apps.iks.services import (
    ReportError,
    confirmation as iks_confirmation,
    create_report,
    interpret_observation,
    unclassified_reply,
)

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
            upper_text = raw_text.upper()
            if first_token == "NYORESA" or "SHONA" in upper_text or "SN" in upper_text:
                lang = AlertRecipient.LANG_SHONA
            else:
                lang = AlertRecipient.LANG_ENGLISH

            register_or_update_recipient(
                phone=phone,
                source=AlertRecipient.REG_SMS,
                language=lang,
                channel=AlertRecipient.CHANNEL_SMS,
            )
            reply_parts = list(sms_registration_parts(lang))
            reply_message = "\n".join(reply_parts)

        # 2. Opt-out / Unsubscribe keywords
        elif first_token in ("STOP", "UNREGISTER", "KANZURA", "QUIT", "CANCEL"):
            action = "unregister"
            deactivate_recipient(phone)
            reply_message = (
                "Muzaguard: Nhamba yenyu yadzimwa kubva muyambiro dze mafashamo. "
                "Tumirai REGISTER kunyoresa zvakare. / Unsubscribed. Reply REGISTER to rejoin."
            )
            reply_parts = [reply_message]

        # 3. Help keywords
        elif first_token in ("HELP", "RUBATSIRO", "INFO"):
            action = "help"
            reply_message = (
                "Muzaguard: Tumirai REGISTER kunyoresa yambiro, STOP kurega, "
                "kana REPORT [chiratidzo] [1-5] kupa chirevo chemvura."
            )
            reply_parts = [reply_message]

        # 4. Flood sign reporting via SMS.
        #    "river_muddy 4" still works. Plain English or Shona is matched by
        #    the keyword dictionary. Unmatched words are saved for review.
        else:
            report_text = " ".join(tokens[1:]) if first_token == "REPORT" and len(tokens) > 1 else raw_text
            if not report_text.strip():
                action = "fallback"
                reply_message = (
                    "Muzaguard Chadereka Ward 1: Tumirai REGISTER kunyoresa yambiro, "
                    "STOP kurega, kana HELP kuona mirayiro. / Send REGISTER to join or HELP for info."
                )
                reply_parts = [reply_message]
            else:
                try:
                    indicators, confidence, location, mode = interpret_observation(report_text)
                except ReportError as exc:
                    action = "fallback"
                    reply_message = exc.message
                    reply_parts = [reply_message]
                else:
                    action = "report"
                    created = create_report(
                        indicator=indicators[0] if indicators else None,
                        matched_indicators=indicators,
                        source=IksReport.SOURCE_USSD,
                        confidence=confidence,
                        location=location,
                        phone=phone,
                        raw_message=raw_text,
                        notes="Reported via inbound SMS",
                    )
                    if created is None:
                        action = "fallback"
                        reply_message = (
                            "Muzaguard could not save that report. Please send it again. "
                            "Hatina kukwanisa kuchengeta chirevo. Tumirai zvakare."
                        )
                    elif mode == "unclassified":
                        reply_message = unclassified_reply()
                    else:
                        reply_message = iks_confirmation(indicators, confidence)
                    reply_parts = [reply_message]

        # Send automated SMS response back to user. Registration is several
        # short parts so each one fits in a single SMS.
        sms_client = get_sms_client()
        for part in reply_parts:
            try:
                sms_client.send_sms(phone, part)
            except Exception:
                logger.exception("Failed sending reply SMS")

        # Return response (support Twilio TwiML format if requested by header or standard JSON)
        accept_header = request.headers.get("Accept", "")
        if "text/xml" in accept_header or "application/xml" in accept_header:
            twiml = f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{reply_message}</Message></Response>'
            from django.http import HttpResponse

            return HttpResponse(twiml, content_type="text/xml; charset=utf-8")

        from apps.core.phone_crypto import mask_phone

        return Response(
            {
                "status": "processed",
                "action": action,
                "phone": mask_phone(phone),
                "reply": reply_message,
            },
            status=status.HTTP_200_OK,
        )

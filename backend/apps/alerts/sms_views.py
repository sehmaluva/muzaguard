"""Inbound SMS Webhook for user registration, opt-out, and flood indicator reporting."""

import logging
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alerts.models import AlertRecipient
from apps.alerts.phones import normalize_phone
from apps.alerts.registration import (
    parse_sms_registration,
    save_completed_registration,
    sms_format_example,
    sms_success_reply,
    split_sms,
)
from apps.alerts.services import (
    deactivate_recipient,
    get_sms_client,
)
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

        # 1. One-message registration: REG Name, Ward, Village
        parsed = parse_sms_registration(raw_text)
        if parsed is not None:
            if not parsed["ok"]:
                action = "register_invalid"
                reply_message = sms_format_example(parsed["language"], parsed["keyword"])
            else:
                action = "register"
                recipient = save_completed_registration(
                    phone=phone,
                    name=parsed["name"],
                    ward=parsed["ward"],
                    village=parsed["village"],
                    community_role=parsed["community_role"],
                    language=parsed["language"],
                    source=AlertRecipient.REG_SMS,
                    channel=AlertRecipient.CHANNEL_SMS,
                )
                if recipient is None:
                    action = "register_invalid"
                    reply_message = sms_format_example(parsed["language"], parsed["keyword"])
                else:
                    reply_message = sms_success_reply(recipient, parsed["keyword"])
            reply_parts = split_sms(reply_message)

        # 2. Opt-out / Unsubscribe keywords
        elif first_token in ("STOP", "UNREGISTER", "KANZURA", "QUIT", "CANCEL"):
            action = "unregister"
            deactivate_recipient(phone)
            reply_message = (
                "MuzaGuard: Nhamba yenyu yadzimwa kubva muyambiro dze mafashamo. "
                "Tumirai REGISTER kunyoresa zvakare. / Unsubscribed. Reply REGISTER to rejoin."
            )
            reply_parts = [reply_message]

        # 3. Help keywords
        elif first_token in ("HELP", "RUBATSIRO", "INFO"):
            action = "help"
            reply_message = (
                "MuzaGuard: Tumirai REG Zita, Ward, Musha (semuenzaniso REG Tendai Moyo, Ward 1, Mapurazi village). "
                "STOP kurega. Kana nyorai zvamunoona."
            )
            reply_parts = [reply_message]

        # 4. Flood sign reporting via SMS.
        #    "R1 4" still works. Plain English or Shona is matched by
        #    the keyword dictionary. Unmatched words are saved for review.
        else:
            report_text = " ".join(tokens[1:]) if first_token == "REPORT" and len(tokens) > 1 else raw_text
            if not report_text.strip():
                action = "fallback"
                reply_message = (
                    "MuzaGuard: Send REG Name, Ward, Village to join, STOP to leave, "
                    "or describe what you see. Muenzaniso: REG Tendai Moyo, Ward 1, Mapurazi village."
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
                    from apps.alerts.trusted import channel_block_reason

                    blocked = channel_block_reason(phone)
                    if blocked:
                        action = "report_refused"
                        reply_message = blocked
                        reply_parts = split_sms(reply_message)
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
                                "MuzaGuard could not save that report. Please send it again. "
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

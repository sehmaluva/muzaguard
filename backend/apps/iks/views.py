import hmac
import logging

from django.conf import settings
from django.db.models import Prefetch
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

from apps.alerts.models import AlertRecipient
from apps.alerts.phones import normalize_phone
from apps.alerts.registration import handle_whatsapp_turn
from apps.alerts.sanitizer import sanitize_error
from apps.alerts.services import get_whatsapp_client
from apps.core.permissions import IsRescueCoordinator, IsViewerOrAbove
from apps.core.phone_crypto import mask_phone

from .models import IksMedia, IksReport, Indicator
from .serializers import IksReportSerializer, IndicatorSerializer
from .services import (
    DuplicateWhatsAppMessage,
    ReportError,
    active_indicators,
    corroboration,
    explain_report_effect,
    handle_ussd,
    handle_whatsapp_statuses,
    ingest_whatsapp_message,
    whatsapp_help_message,
    whatsapp_messages_from_payload,
    whatsapp_signature_is_valid,
)


def _reply_target(phone: str, recipient: AlertRecipient | None = None) -> str:
    """Number Meta should accept for a webhook reply.

    Flood broadcasts already send ``recipient.phone_number`` and succeed on
    the test allow-list. The webhook ``from`` value can differ (no plus, or a
    trunk 0 after 263), so prefer the decrypted stored number, then the
    normalised E.164 form, then the raw value.
    """

    if recipient is not None and recipient.phone_number:
        return recipient.phone_number

    normalized = normalize_phone(phone)
    if normalized:
        found = AlertRecipient.objects.filter(phone_number=normalized).first()
        if found is not None and found.phone_number:
            return found.phone_number
        return normalized
    return str(phone or "")


def _send_whatsapp_reply(wa_client, destination: str, body: str) -> None:
    """Send a reply. Log a masked failure and let the webhook still return 200."""

    try:
        if isinstance(body, dict):
            wa_client.send_interactive(destination, body)
        else:
            wa_client.send_message(destination, body)
    except Exception as exc:
        logger.warning(
            "WhatsApp reply was not accepted for %s: %s",
            mask_phone(destination) or "[redacted-phone]",
            sanitize_error(str(exc)) or exc.__class__.__name__,
        )


class IndicatorListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        return Response(IndicatorSerializer(active_indicators(), many=True).data)


class IksReportListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsRescueCoordinator()]
        return [IsViewerOrAbove()]

    def get(self, request):
        reports = (
            IksReport.objects.select_related("indicator", "recorded_by", "read_by")
            .prefetch_related(
                "matched_indicators",
                Prefetch("media_files", queryset=IksMedia.objects.defer("data")),
            )
        )
        return Response(IksReportSerializer(reports[:100], many=True, context={"request": request}).data)

    def post(self, request):
        serializer = IksReportSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        report = serializer.save(
            source=IksReport.SOURCE_FOCAL_PERSON,
            recorded_by=request.user,
        )
        return Response(
            IksReportSerializer(report, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class IksUnreadCountView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        unread = IksReport.objects.filter(read_at__isnull=True).count()
        return Response({"unread_count": unread})


class IksReportMarkReadView(APIView):
    """Mark a report read when a dashboard user opens it."""

    permission_classes = [IsViewerOrAbove]

    def post(self, request, pk):
        report = get_object_or_404(
            IksReport.objects.select_related("indicator", "recorded_by", "read_by"),
            pk=pk,
        )
        if report.read_at is None:
            report.read_at = timezone.now()
            report.read_by = request.user
            report.save(update_fields=["read_at", "read_by"])
        payload = IksReportSerializer(report, context={"request": request}).data
        payload["effect"] = explain_report_effect(report)
        return Response(payload)


class IksMediaDownloadView(APIView):
    """Serve a stored photo or voice note to a signed-in dashboard user."""

    permission_classes = [IsViewerOrAbove]

    def get(self, request, report_id, media_id):
        media = get_object_or_404(IksMedia.objects.only(
            "id", "report_id", "content_type", "filename", "data", "kind"
        ), pk=media_id, report_id=report_id)
        payload = bytes(media.data) if not isinstance(media.data, (bytes, bytearray)) else bytes(media.data)
        response = HttpResponse(payload, content_type=media.content_type or "application/octet-stream")
        filename = media.filename or f"iks-{media.kind}"
        response["Content-Disposition"] = f'inline; filename="{filename}"'
        response["Content-Length"] = str(len(payload))
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class CorroborationView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        return Response(corroboration())


class UssdCallbackView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        return self._handle(request)

    def post(self, request):
        return self._handle(request)

    def _handle(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        session_id = str(
            data.get("sessionId")
            or request.POST.get("sessionId")
            or request.GET.get("sessionId")
            or ""
        ).strip()
        service_code = str(
            data.get("serviceCode")
            or request.POST.get("serviceCode")
            or request.GET.get("serviceCode")
            or ""
        ).strip()
        text = str(
            data.get("text")
            or request.POST.get("text")
            or request.GET.get("text")
            or ""
        ).strip()
        phone = str(
            data.get("phoneNumber")
            or data.get("phone")
            or request.POST.get("phoneNumber")
            or request.POST.get("phone")
            or request.GET.get("phoneNumber")
            or request.GET.get("phone")
            or ""
        ).strip()
        logger.info(
            "USSD session callback: session=%s, serviceCode=%s, text_length=%s",
            session_id,
            service_code,
            len(text),
        )
        # Handle Africa's Talking session event notifications (session finished, timeout, etc.)
        status_val = str(data.get("status") or request.POST.get("status") or "").strip()
        if status_val or "reason" in data or "durationInSeconds" in data:
            logger.info(
                "USSD session event completed: session=%s, status=%s, reason=%s",
                session_id,
                status_val,
                data.get("reason"),
            )
            return HttpResponse("OK", content_type="text/plain; charset=utf-8")

        try:
            body = handle_ussd(text, phone, service_code=service_code, session_id=session_id)
        except Exception as e:
            logger.exception("USSD processing error: %s", e)
            body = "END Service temporarily unavailable. Please try again shortly. / Hurongwa hwambomira, edzai zvakare."
        return HttpResponse(body, content_type="text/plain; charset=utf-8")


class WhatsAppWebhookView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        mode = request.query_params.get("hub.mode") or ""
        token = str(request.query_params.get("hub.verify_token") or "")
        challenge = request.query_params.get("hub.challenge", "")
        expected = self._expected_verify_token()
        if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
            return HttpResponse(challenge, content_type="text/plain")
        return Response({"detail": "Verification failed."}, status=status.HTTP_403_FORBIDDEN)

    def _expected_verify_token(self):
        configured = (getattr(settings, "WHATSAPP_VERIFY_TOKEN", "") or "").strip()
        if configured:
            return configured
        if settings.DEBUG:
            return "muzaguard-dev"
        return ""

    def post(self, request):
        # Signature is over the raw bytes. Read them before request.data parses the body.
        raw_body = request.body or b""
        signature = request.META.get("HTTP_X_HUB_SIGNATURE_256", "")
        if not whatsapp_signature_is_valid(raw_body, signature):
            return Response({"detail": "Invalid signature."}, status=status.HTTP_403_FORBIDDEN)

        payload = request.data if isinstance(request.data, dict) else {}
        # Reconcile asynchronous delivery statuses (delivered / read / failed) from Meta
        handle_whatsapp_statuses(payload)

        incoming = whatsapp_messages_from_payload(payload)
        if not incoming:
            return Response({"replies": [], "status": "processed"})
        replies = []
        wa_client = get_whatsapp_client()

        for message in incoming:
            phone = message.get("phone", "")
            text = (message.get("text") or "").strip()
            message_type = (message.get("message_type") or "text").lower()

            if message_type in ("text", "interactive"):
                from .menus import whatsapp_turn
                result = whatsapp_turn(phone, text, message.get("message_id") or "")
                if result is not None:
                    reply = result["reply"]
                    _send_whatsapp_reply(wa_client, _reply_target(phone), reply)
                    replies.append(result)
                continue

            # Registration owns the message until it is finished. A photo caption
            # is an answer during registration and an observation afterwards.
            turn = handle_whatsapp_turn(
                phone=phone,
                text=text,
                message_id=message.get("message_id") or "",
                message_type=message_type,
            )
            if turn is not None:
                reply = turn["reply"]
                _send_whatsapp_reply(wa_client, _reply_target(phone, turn.get("recipient")), reply)
                replies.append({"reply": reply, "saved": turn["saved"], "action": turn["action"]})
                continue

            # Documents and video are not observations. Photos and voice notes are.
            if message_type in ("document", "video", "sticker"):
                reply = whatsapp_help_message()
                _send_whatsapp_reply(wa_client, _reply_target(phone), reply)
                replies.append({"reply": reply, "saved": False, "action": "error"})
                continue

            try:
                report, reply = ingest_whatsapp_message(
                    phone=phone,
                    text=text,
                    reported_at=message.get("reported_at"),
                    media_type=message.get("media_type", "none"),
                    media_url=message.get("media_url", ""),
                    media_caption=message.get("media_caption", ""),
                    media_mime_type=message.get("media_mime_type", ""),
                    location=message.get("location"),
                    message_id=message.get("message_id") or "",
                    submitted_at=message.get("submitted_at"),
                )
                _send_whatsapp_reply(wa_client, _reply_target(phone), reply)
                replies.append(
                    {
                        "reply": reply,
                        "saved": True,
                        "action": "report",
                        "report": IksReportSerializer(report, context={"request": request}).data,
                    }
                )
            except DuplicateWhatsAppMessage:
                replies.append({"reply": "", "saved": False, "action": "duplicate"})
            except ReportError as exc:
                _send_whatsapp_reply(wa_client, _reply_target(phone), exc.message)
                replies.append({"reply": exc.message, "saved": False, "action": "error"})

        # Meta retries any non-200 and would send the reply again. Describe the
        # outcome in JSON, but always acknowledge a signed post.
        return Response({"replies": replies}, status=status.HTTP_200_OK)


class IksAudioReviewView(APIView):
    """A person classifies a stored voice note. Audio does not classify itself."""

    permission_classes = [IsRescueCoordinator]

    def post(self, request, pk):
        report = get_object_or_404(IksReport.objects.select_related("indicator"), pk=pk)
        if report.media_type != IksReport.MEDIA_AUDIO or report.audio_review != "awaiting":
            return Response(
                {"detail": "Only an unreviewed voice note can be classified."},
                status=status.HTTP_409_CONFLICT,
            )
        decision = str(request.data.get("decision") or "").strip()
        if decision == "not_a_sign":
            report.audio_review = "not_a_sign"
            report.indicator = None
            report.save(update_fields=["audio_review", "indicator"])
            report.matched_indicators.clear()
            return Response(IksReportSerializer(report, context={"request": request}).data)
        code = str(request.data.get("indicator_code") or "").strip()
        try:
            confidence = int(request.data.get("confidence"))
        except (TypeError, ValueError):
            confidence = 0
        if not code or not 1 <= confidence <= 5:
            return Response(
                {"detail": "Choose an indicator and a confidence from 1 to 5."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        indicator = Indicator.objects.filter(code=code, active=True).first()
        if indicator is None:
            return Response({"detail": "That indicator is not active."}, status=status.HTTP_400_BAD_REQUEST)
        report.indicator = indicator
        report.confidence = confidence
        report.audio_review = "classified"
        report.save(update_fields=["indicator", "confidence", "audio_review"])
        report.matched_indicators.set([indicator])
        return Response(IksReportSerializer(report, context={"request": request}).data)

from django.conf import settings
from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsRescueCoordinator, IsViewerOrAbove

from .models import IksReport
from .serializers import IksReportSerializer, IndicatorSerializer
from .services import (
    ReportError,
    active_indicators,
    corroboration,
    handle_ussd,
    ingest_whatsapp_message,
    whatsapp_messages_from_payload,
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
        reports = IksReport.objects.select_related("indicator", "recorded_by")
        return Response(IksReportSerializer(reports[:100], many=True).data)

    def post(self, request):
        serializer = IksReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = serializer.save(
            source=IksReport.SOURCE_FOCAL_PERSON,
            recorded_by=request.user,
        )
        return Response(IksReportSerializer(report).data, status=status.HTTP_201_CREATED)


class CorroborationView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        return Response(corroboration())


class UssdCallbackView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        body = handle_ussd(
            request.data.get("text", ""),
            request.data.get("phoneNumber", ""),
        )
        return HttpResponse(body, content_type="text/plain; charset=utf-8")


class WhatsAppWebhookView(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        mode = request.query_params.get("hub.mode")
        token = request.query_params.get("hub.verify_token")
        challenge = request.query_params.get("hub.challenge", "")
        expected = getattr(settings, "WHATSAPP_VERIFY_TOKEN", "muzaguard-dev")
        if mode == "subscribe" and token == expected:
            return HttpResponse(challenge, content_type="text/plain")
        return Response({"detail": "Verification failed."}, status=status.HTTP_403_FORBIDDEN)

    def post(self, request):
        incoming = whatsapp_messages_from_payload(request.data)
        if not incoming:
            return Response({"replies": []})
        replies = []
        for message in incoming:
            try:
                report, reply = ingest_whatsapp_message(
                    phone=message["phone"],
                    text=message["text"],
                    reported_at=message.get("reported_at"),
                    media_type=message.get("media_type", "none"),
                    media_url=message.get("media_url", ""),
                    media_caption=message.get("media_caption", ""),
                    media_mime_type=message.get("media_mime_type", ""),
                    location=message.get("location"),
                )
            except ReportError as exc:
                replies.append({"reply": exc.message, "saved": False})
                continue
            replies.append(
                {
                    "reply": reply,
                    "saved": True,
                    "report": IksReportSerializer(report).data,
                }
            )
        saved = any(item["saved"] for item in replies)
        return Response(
            {"replies": replies},
            status=status.HTTP_201_CREATED if saved else status.HTTP_400_BAD_REQUEST,
        )

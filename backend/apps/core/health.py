"""System and Channel Gateways Health Diagnostics."""

import logging
import time

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alerts.africastalking_client import AfricasTalkingClient
from apps.alerts.whatsapp_client import MetaWhatsAppClient

logger = logging.getLogger(__name__)


@require_GET
def liveness(request):
    """Process liveness for the load balancer.

    This must not touch the database. Render probes it every few seconds, and
    a query here would keep Neon from scaling to zero. Dashboard diagnostics
    stay on ``/api/health/``.
    """
    return JsonResponse({"status": "ok"})


class HealthCheckView(APIView):
    """Channel and database diagnostics for the dashboard.

    Do not point a load balancer at this view. It queries Postgres, including
    a sensor-reading count, so a frequent probe keeps Neon awake.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        now = timezone.now()
        health_data = {
            "status": "healthy",
            "timestamp": now.isoformat(),
            "environment": "development" if settings.DEBUG else "production",
            "database": {
                "status": "connected",
                "engine": settings.DATABASES.get("default", {}).get("ENGINE", "postgis"),
                "latency_ms": None,
                "error": None,
            },
            "gateways": {},
        }

        # 1. Database Health Check
        t0 = time.perf_counter()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            health_data["database"]["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        except Exception as exc:
            logger.warning("Database health check failed: %s", exc)
            health_data["database"]["status"] = "disconnected"
            health_data["database"]["error"] = str(exc)
            health_data["status"] = "degraded"

        # 2. Africa's Talking Gateway (SMS & USSD)
        try:
            at_client = AfricasTalkingClient()
            at_username = getattr(settings, "AFRICASTALKING_USERNAME", "")
            at_has_key = bool(getattr(settings, "AFRICASTALKING_API_KEY", ""))
            at_mode = "mock" if at_client.using_mock else "live"
            health_data["gateways"]["africastalking"] = {
                "name": "Africa's Talking (SMS & USSD)",
                "status": "operational",
                "mode": at_mode,
                "configured": bool(at_username and at_has_key),
                "username": at_username if at_username else "(not set)",
                "sender_id": getattr(settings, "AFRICASTALKING_SENDER_ID", None),
                "inbound_sms_endpoint": "/api/alerts/sms/incoming/",
                "ussd_endpoint": "/api/iks/ussd/",
                "ussd_service_code": getattr(settings, "USSD_SERVICE_CODE", "*384#"),
            }
        except Exception as exc:
            health_data["gateways"]["africastalking"] = {
                "name": "Africa's Talking (SMS & USSD)",
                "status": "error",
                "error": str(exc),
            }

        # 3. Meta WhatsApp Business Cloud API Gateway
        try:
            wa_client = MetaWhatsAppClient()
            wa_token = getattr(settings, "WHATSAPP_ACCESS_TOKEN", "")
            wa_phone_id = getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
            wa_mode = "mock" if wa_client.using_mock else "live"
            health_data["gateways"]["whatsapp"] = {
                "name": "Meta WhatsApp Business Platform",
                "status": "operational",
                "mode": wa_mode,
                "configured": bool(wa_token and wa_phone_id),
                "phone_number_id": wa_phone_id if wa_phone_id else "(not set)",
                "api_version": getattr(settings, "WHATSAPP_API_VERSION", "v26.0"),
                "webhook_endpoint": "/api/iks/whatsapp/",
                "verify_token_configured": bool(getattr(settings, "WHATSAPP_VERIFY_TOKEN", "")),
            }
        except Exception as exc:
            health_data["gateways"]["whatsapp"] = {
                "name": "Meta WhatsApp Business Platform",
                "status": "error",
                "error": str(exc),
            }

        # 4. Twilio SMS Fallback Gateway
        twilio_sid = getattr(settings, "TWILIO_ACCOUNT_SID", "")
        health_data["gateways"]["twilio"] = {
            "name": "Twilio SMS Gateway",
            "status": "operational" if twilio_sid else "standby",
            "configured": bool(twilio_sid),
            "account_sid_masked": f"{twilio_sid[:6]}..." if twilio_sid else None,
        }

        # 5. IoT Sensors Telemetry Gateway
        try:
            from apps.sensors.models import SensorReading

            device_api_key_set = bool(getattr(settings, "MUZAGUARD_DEVICE_API_KEY", ""))
            readings_count = 0
            latest_reading = None

            if health_data["database"]["status"] == "connected":
                try:
                    readings_count = SensorReading.objects.count()
                    latest_reading = SensorReading.objects.order_by("-recorded_at").first()
                except Exception:
                    pass

            health_data["gateways"]["sensors"] = {
                "name": "ESP32 Field Node Telemetry",
                "status": "streaming" if readings_count > 0 else "ready",
                "api_key_configured": device_api_key_set,
                "ingest_endpoint": "/api/sensors/readings/",
                "total_readings": readings_count,
                "latest_device_id": latest_reading.device_id if latest_reading else None,
                "latest_recorded_at": latest_reading.recorded_at.isoformat() if latest_reading else None,
            }
        except Exception as exc:
            health_data["gateways"]["sensors"] = {
                "name": "ESP32 Field Node Telemetry",
                "status": "error",
                "error": str(exc),
            }

        http_status = (
            status.HTTP_200_OK
            if health_data["status"] in ("healthy", "degraded")
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(health_data, status=http_status)

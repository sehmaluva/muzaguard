import secrets

from django.conf import settings
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsViewerOrAbove
from apps.monitoring.identity import bind_node_for_submission
from apps.sensors.history import parse_max_points, thin_readings
from apps.sensors.models import SensorReading
from apps.sensors.realtime import broadcast_reading
from apps.sensors.serializers import SensorReadingSerializer


class SensorReadingPagination(PageNumberPagination):
    page_size = 100
    page_size_query_param = "page_size"
    max_page_size = 1000


class SensorReadingListCreateView(APIView):
    # No throttle. A demo station may post once every 2 seconds.
    throttle_classes = []

    def post(self, request):
        supplied_key = request.headers.get("X-Device-API-Key", "")
        expected_key = getattr(settings, "MUZAGUARD_DEVICE_API_KEY", "")
        if not expected_key or not secrets.compare_digest(supplied_key, expected_key):
            return Response(
                {"detail": "Invalid or missing device API key."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        serializer = SensorReadingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        device_id = serializer.validated_data["device_id"]
        node, error = bind_node_for_submission(
            device_id,
            request.headers.get("X-Node-Key", ""),
        )
        if error:
            return Response({"detail": error}, status=status.HTTP_403_FORBIDDEN)
        reading = serializer.save(is_simulated=node.is_simulated)
        from apps.forecasting.recording import record_reading_assessment

        assessment = record_reading_assessment(reading)
        broadcast_reading(reading)
        payload = SensorReadingSerializer(reading).data
        level = (getattr(assessment, "risk_level", "") or "normal").lower() or "normal"
        payload["risk_level"] = level
        payload["alert_level"] = level
        return Response(payload, status=status.HTTP_201_CREATED)

    def get_permissions(self):
        return [IsViewerOrAbove()] if self.request.method == "GET" else [AllowAny()]

    def get(self, request):
        queryset = SensorReading.objects.all()
        device_id = request.query_params.get("device_id")
        if device_id:
            queryset = queryset.filter(device_id=device_id)
        since = request.query_params.get("since")
        if since:
            parsed_since = parse_datetime(since)
            if parsed_since is None:
                return Response(
                    {"since": ["Enter a valid ISO-8601 timestamp."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            queryset = queryset.filter(recorded_at__gte=parsed_since)

        max_points, max_points_error = parse_max_points(request.query_params.get("max_points"))
        if max_points_error:
            return Response(
                {"max_points": [max_points_error]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if max_points is not None:
            thinned = thin_readings(queryset, max_points)
            data = SensorReadingSerializer(thinned, many=True).data
            return Response(
                {"count": len(data), "next": None, "previous": None, "results": data}
            )

        paginator = SensorReadingPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        serializer = SensorReadingSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class LatestSensorReadingsView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        # PostgreSQL DISTINCT ON selects the newest row per device in one query.
        readings = SensorReading.objects.order_by(
            "device_id", "-recorded_at", "-created_at", "-pk"
        ).distinct("device_id")
        return Response(SensorReadingSerializer(readings, many=True).data)

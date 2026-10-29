from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdmin, IsRescueCoordinator, IsViewerOrAbove

from .models import Alert, AlertRecipient
from .serializers import AlertRecipientSerializer, AlertSerializer
from .services import (
    ApprovalError,
    NoActivePrimaryRecipients,
    approve_alert,
    check_and_escalate_unacknowledged_alerts,
    reject_alert,
    trigger_alert_for_device,
)


class AlertPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class AlertTriggerView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, device_id):
        try:
            alerts = trigger_alert_for_device(device_id)
        except NoActivePrimaryRecipients as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        if not alerts:
            return Response({"detail": "No high-risk alert was needed.", "alerts": []})
        return Response(AlertSerializer(alerts, many=True).data, status=status.HTTP_201_CREATED)


class AlertListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        queryset = Alert.objects.all()
        if request.query_params.get("device_id"):
            queryset = queryset.filter(device_id=request.query_params["device_id"])
        if request.query_params.get("status"):
            queryset = queryset.filter(status=request.query_params["status"])
        paginator = AlertPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(AlertSerializer(page, many=True).data)


class AlertDetailView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        return Response(AlertSerializer(alert).data)


class AlertDecisionView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, alert_id, action):
        handler = approve_alert if action == "approve" else reject_alert
        try:
            alert = handler(alert_id, request.user, request.data.get("reason", ""))
        except ApprovalError as exc:
            return Response({"detail": str(exc)}, status=exc.status_code)
        return Response(AlertSerializer(alert).data)


class AlertApproveView(AlertDecisionView):
    def post(self, request, alert_id):
        return super().post(request, alert_id, "approve")


class AlertRejectView(AlertDecisionView):
    def post(self, request, alert_id):
        return super().post(request, alert_id, "reject")


class AlertAcknowledgeView(APIView):
    permission_classes = [IsRescueCoordinator]

    def post(self, request, alert_id):
        alert = get_object_or_404(Alert, pk=alert_id)
        if alert.status == Alert.STATUS_ACKNOWLEDGED or alert.acknowledged_at:
            return Response({"detail": "Alert is already acknowledged."}, status=status.HTTP_409_CONFLICT)
        alert.status = Alert.STATUS_ACKNOWLEDGED
        alert.acknowledged_at = timezone.now()
        alert.save(update_fields=["status", "acknowledged_at"])
        return Response(AlertSerializer(alert).data)


class AlertEscalationCheckView(APIView):
    permission_classes = [IsAdmin]

    def post(self, request):
        alerts = check_and_escalate_unacknowledged_alerts()
        return Response({"count": len(alerts), "alerts": AlertSerializer(alerts, many=True).data})


class AlertRecipientListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsRescueCoordinator()]
        return [IsViewerOrAbove()]

    def get(self, request):
        queryset = AlertRecipient.objects.all()
        if request.query_params.get("role"):
            queryset = queryset.filter(role=request.query_params["role"])
        if request.query_params.get("is_active"):
            active = request.query_params["is_active"].lower() in ("true", "1", "yes")
            queryset = queryset.filter(is_active=active)
        return Response(AlertRecipientSerializer(queryset, many=True).data)

    def post(self, request):
        serializer = AlertRecipientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        recipient = serializer.save(registered_via=AlertRecipient.REG_WEB)
        return Response(AlertRecipientSerializer(recipient).data, status=status.HTTP_201_CREATED)


class AlertRecipientDetailView(APIView):
    permission_classes = [IsRescueCoordinator]

    def get(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        return Response(AlertRecipientSerializer(recipient).data)

    def patch(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        serializer = AlertRecipientSerializer(recipient, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        recipient = serializer.save()
        return Response(AlertRecipientSerializer(recipient).data)

    def delete(self, request, pk):
        recipient = get_object_or_404(AlertRecipient, pk=pk)
        recipient.is_active = False
        recipient.save(update_fields=["is_active"])
        return Response(status=status.HTTP_204_NO_CONTENT)


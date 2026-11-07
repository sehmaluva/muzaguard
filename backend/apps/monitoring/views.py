from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsRescueCoordinator, IsViewerOrAbove
from apps.monitoring.models import MonitoringNode
from apps.monitoring.serializers import MonitoringNodeUpdateSerializer
from apps.monitoring.services import summarize_node, summarize_nodes


class MonitoringNodeListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        return Response(summarize_nodes())


class MonitoringNodeDetailView(APIView):
    permission_classes = [IsRescueCoordinator]

    def patch(self, request, device_id):
        node = get_object_or_404(MonitoringNode, device_id=device_id)
        serializer = MonitoringNodeUpdateSerializer(node, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(summarize_node(node))

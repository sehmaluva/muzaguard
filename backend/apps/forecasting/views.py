from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsViewerOrAbove

from .decision import assess_flood_risk
from .models import RiskAssessment
from .review import build_review
from .serializers import RiskAssessmentSerializer


class FloodAssessmentView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, device_id):
        return Response(assess_flood_risk(device_id).to_dict())


class FloodReviewView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, device_id):
        return Response(build_review(device_id))


class RiskAssessmentListView(APIView):
    """Stored decision snapshots, including the timestamps used for latency."""

    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        queryset = RiskAssessment.objects.all()
        device_id = request.query_params.get("device_id")
        if device_id:
            queryset = queryset.filter(device_id=device_id)
        queryset = queryset[:500]
        return Response(RiskAssessmentSerializer(queryset, many=True).data)

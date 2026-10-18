from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsViewerOrAbove

from .decision import assess_flood_risk
from .review import build_review


class FloodAssessmentView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, device_id):
        return Response(assess_flood_risk(device_id).to_dict())


class FloodReviewView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request, device_id):
        return Response(build_review(device_id))

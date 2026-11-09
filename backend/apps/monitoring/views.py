import secrets

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import Profile
from apps.core.permissions import IsRescueCoordinator, IsViewerOrAbove, has_minimum_role
from apps.monitoring.identity import HARDWARE_NOTE, hash_node_key
from apps.monitoring.models import MonitoringNode
from apps.monitoring.serializers import MonitoringNodeCreateSerializer, MonitoringNodeUpdateSerializer
from apps.monitoring.services import summarize_node, summarize_nodes

_KEY_FIELDS = {"node_key", "provision_node_key", "clear_node_key"}
_DEMO_FIELDS = {
    "indoor_demo",
    "demo_height_cm",
    "demo_watch_cm",
    "demo_danger_cm",
    "demo_rate_window_minutes",
}


def _issue_key(node, raw: str) -> str:
    node.node_key_hash = hash_node_key(raw)
    node.save(update_fields=["node_key_hash"])
    return raw


class MonitoringNodeListView(APIView):
    permission_classes = [IsViewerOrAbove]

    def get(self, request):
        return Response(summarize_nodes())

    def post(self, request):
        if not has_minimum_role(request.user, Profile.ROLE_ADMIN):
            return Response({"detail": "Admin access is required."}, status=status.HTTP_403_FORBIDDEN)
        serializer = MonitoringNodeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if MonitoringNode.objects.filter(device_id=data["device_id"]).exists():
            return Response(
                {"detail": "A station with that device id already exists."},
                status=status.HTTP_409_CONFLICT,
            )
        issued = ""
        try:
            with transaction.atomic():
                node = MonitoringNode.objects.create(
                    device_id=data["device_id"],
                    name=data["name"],
                    village=data["village"],
                    ward=data["ward"],
                    is_simulated=data["is_simulated"],
                    indoor_demo=data.get("indoor_demo", False),
                    demo_height_cm=data.get("demo_height_cm", 30),
                    demo_watch_cm=data.get("demo_watch_cm", 10),
                    demo_danger_cm=data.get("demo_danger_cm", 5),
                    demo_rate_window_minutes=data.get("demo_rate_window_minutes", 2),
                    hardware_note=HARDWARE_NOTE,
                )
                if data.get("provision_node_key"):
                    issued = _issue_key(node, secrets.token_urlsafe(18))
                elif data.get("node_key"):
                    issued = _issue_key(node, data["node_key"])
        except IntegrityError:
            return Response(
                {"detail": "A station with that device id already exists."},
                status=status.HTTP_409_CONFLICT,
            )
        body = {"node": summarize_node(node)}
        if issued:
            body["node_key"] = issued
            body["node_key_notice"] = "Shown once. MuzaGuard stores only a hash of this key."
        return Response(body, status=status.HTTP_201_CREATED)


class MonitoringNodeDetailView(APIView):
    permission_classes = [IsRescueCoordinator]

    def patch(self, request, device_id):
        node = get_object_or_404(MonitoringNode, device_id=device_id)
        incoming = set(request.data.keys()) if hasattr(request.data, "keys") else set()
        if incoming & _KEY_FIELDS and not has_minimum_role(request.user, Profile.ROLE_ADMIN):
            return Response({"detail": "Admin access is required."}, status=status.HTTP_403_FORBIDDEN)
        if incoming & _DEMO_FIELDS and not has_minimum_role(request.user, Profile.ROLE_ADMIN):
            return Response(
                {"detail": "Only an admin can change the Indoor bucket profile."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if "is_simulated" in incoming and not has_minimum_role(request.user, Profile.ROLE_ADMIN):
            return Response(
                {"detail": "Only an admin can change whether a station is simulated."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if "device_id" in incoming and request.data.get("device_id") != node.device_id:
            return Response(
                {"detail": "The device id cannot be changed. Create another station instead."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = MonitoringNodeUpdateSerializer(node, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        issued = ""
        if has_minimum_role(request.user, Profile.ROLE_ADMIN):
            if request.data.get("clear_node_key") and (
                request.data.get("provision_node_key") or (request.data.get("node_key") or "").strip()
            ):
                return Response(
                    {"detail": "Clear the station key or issue a new one, not both."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if "is_simulated" in incoming:
                node.is_simulated = bool(request.data.get("is_simulated"))
                node.save(update_fields=["is_simulated"])
            if request.data.get("clear_node_key"):
                node.node_key_hash = None
                node.save(update_fields=["node_key_hash"])
            elif request.data.get("provision_node_key"):
                issued = _issue_key(node, secrets.token_urlsafe(18))
            elif (request.data.get("node_key") or "").strip():
                raw = str(request.data.get("node_key")).strip()
                if len(raw) < 8:
                    return Response(
                        {"detail": "A station key must be at least 8 characters."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                issued = _issue_key(node, raw)
        body = {"node": summarize_node(node)}
        if issued:
            body["node_key"] = issued
            body["node_key_notice"] = "Shown once. MuzaGuard stores only a hash of this key."
        else:
            return Response(summarize_node(node))
        return Response(body)

from django.urls import path

from .views import (
    AlertAcknowledgeView,
    AlertApproveView,
    AlertDetailView,
    AlertEscalationCheckView,
    AlertListView,
    AlertRejectView,
    AlertTriggerView,
)

app_name = "alerts"

urlpatterns = [
    path("trigger/<str:device_id>/", AlertTriggerView.as_view(), name="trigger"),
    path("escalate-check/", AlertEscalationCheckView.as_view(), name="escalate-check"),
    path("<int:alert_id>/approve/", AlertApproveView.as_view(), name="approve"),
    path("<int:alert_id>/reject/", AlertRejectView.as_view(), name="reject"),
    path("<int:alert_id>/acknowledge/", AlertAcknowledgeView.as_view(), name="acknowledge"),
    path("<int:alert_id>/", AlertDetailView.as_view(), name="detail"),
    path("", AlertListView.as_view(), name="list"),
]

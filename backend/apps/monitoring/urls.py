from django.urls import path

from apps.monitoring.views import MonitoringNodeDetailView, MonitoringNodeListView

app_name = "monitoring"

urlpatterns = [
    path("nodes/", MonitoringNodeListView.as_view(), name="nodes"),
    path("nodes/<str:device_id>/", MonitoringNodeDetailView.as_view(), name="node-detail"),
]

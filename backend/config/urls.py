"""
Root URL configuration for the MuzaGuard backend.

Wires up the Django admin and the dashboard authentication API under
``api/auth/``. Remaining per-app API routes will be added under ``api/`` in
later steps as the domain apps gain functionality.
"""

from django.contrib import admin
from django.urls import include, path

from apps.core.health import HealthCheckView, liveness

urlpatterns = [
    path("admin/", admin.site.urls),
    path("healthz/", liveness, name="healthz"),
    path("health/", HealthCheckView.as_view(), name="health"),
    path("api/health/", HealthCheckView.as_view(), name="api-health"),
    path("api/auth/", include("apps.core.urls")),
    path("api/sensors/", include("apps.sensors.urls")),
    path("api/monitoring/", include("apps.monitoring.urls")),
    path("api/forecasting/", include("apps.forecasting.urls")),
    path("api/alerts/", include("apps.alerts.urls")),
    path("api/iks/", include("apps.iks.urls")),
]

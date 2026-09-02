"""
Root URL configuration for the Muzaguard backend.

Scaffold step: only the Django admin is wired up. Per-app API routes will be
added under ``api/`` in later steps as the domain apps gain functionality.
"""

from django.contrib import admin
from django.urls import path

urlpatterns = [
    path("admin/", admin.site.urls),
    # API routes (added incrementally in later steps), e.g.:
    # path("api/sensors/", include("sensors.urls")),
]

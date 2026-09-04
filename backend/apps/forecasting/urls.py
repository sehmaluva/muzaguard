from django.urls import path

from .views import FloodAssessmentView

app_name = "forecasting"

urlpatterns = [
    path(
        "assessment/<str:device_id>/",
        FloodAssessmentView.as_view(),
        name="assessment",
    ),
]

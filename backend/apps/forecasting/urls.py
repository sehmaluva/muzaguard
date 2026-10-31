from django.urls import path

from .views import FloodAssessmentView, FloodReviewView, RiskAssessmentListView

app_name = "forecasting"

urlpatterns = [
    path("assessments/", RiskAssessmentListView.as_view(), name="assessments"),
    path(
        "assessment/<str:device_id>/",
        FloodAssessmentView.as_view(),
        name="assessment",
    ),
    path("review/<str:device_id>/", FloodReviewView.as_view(), name="review"),
]

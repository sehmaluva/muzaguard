from django.urls import path

from .views import FloodAssessmentView, FloodReviewView

app_name = "forecasting"

urlpatterns = [
    path(
        "assessment/<str:device_id>/",
        FloodAssessmentView.as_view(),
        name="assessment",
    ),
    path("review/<str:device_id>/", FloodReviewView.as_view(), name="review"),
]

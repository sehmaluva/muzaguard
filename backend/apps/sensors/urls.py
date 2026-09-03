from django.urls import path

from apps.sensors.views import LatestSensorReadingsView, SensorReadingListCreateView

app_name = "sensors"

urlpatterns = [
    path("readings/", SensorReadingListCreateView.as_view(), name="readings"),
    path(
        "readings/latest/",
        LatestSensorReadingsView.as_view(),
        name="readings-latest",
    ),
]

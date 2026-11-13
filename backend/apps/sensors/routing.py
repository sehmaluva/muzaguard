from django.urls import path

from apps.sensors.consumers import ReadingConsumer

websocket_urlpatterns = [
    path("ws/readings/", ReadingConsumer.as_asgi()),
]

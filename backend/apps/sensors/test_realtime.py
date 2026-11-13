import json
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITransactionTestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.models import Profile
from apps.sensors.consumers import ReadingConsumer
from apps.sensors.models import SensorReading
from apps.sensors.realtime import SENSOR_READINGS_GROUP, reading_payload
from config.asgi import application


class RecordingLayer:
    """In-memory stand-in so the sync ingest path can record a broadcast."""

    def __init__(self):
        self.sent = []

    async def group_send(self, group, message):
        self.sent.append((group, message))


@override_settings(
    MUZAGUARD_DEVICE_API_KEY="test-device-key",
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
)
class ReadingBroadcastTests(APITransactionTestCase):
    def setUp(self):
        self.post_url = reverse("sensors:readings")
        self.user = get_user_model().objects.create_user(
            username="live_viewer", password="ViewerPassword123!"
        )
        Profile.objects.update_or_create(
            user=self.user, defaults={"role": Profile.ROLE_VIEWER}
        )
        self.token = str(RefreshToken.for_user(self.user).access_token)

    def test_post_broadcasts_the_stored_reading(self):
        layer = RecordingLayer()
        with patch("apps.sensors.realtime.get_channel_layer", return_value=layer):
            response = self.client.post(
                self.post_url,
                {
                    "device_id": "ESP32-STATION-01",
                    "water_level_cm": 12.5,
                    "temperature_c": 23.0,
                    "humidity_pct": 55.0,
                    "data_quality_flags": {"rain_detected": False, "buzzer_active": True},
                },
                format="json",
                HTTP_X_DEVICE_API_KEY="test-device-key",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(len(layer.sent), 1)
        group, message = layer.sent[0]
        self.assertEqual(group, SENSOR_READINGS_GROUP)
        self.assertEqual(message["type"], "reading.created")
        self.assertEqual(message["reading"]["device_id"], "ESP32-STATION-01")
        self.assertEqual(message["reading"]["water_level_cm"], 12.5)
        self.assertEqual(message["reading"]["id"], response.data["id"])
        self.assertTrue(message["reading"]["buzzer_active"])
        self.assertEqual(SensorReading.objects.get().water_level_cm, 12.5)

    def test_connected_dashboard_receives_the_broadcast(self):
        async def flow():
            communicator = WebsocketCommunicator(
                application, f"/ws/readings/?token={self.token}"
            )
            connected, _ = await communicator.connect()
            if not connected:
                return False, None
            create = database_sync_to_async(SensorReading.objects.create)
            reading = await create(
                device_id="ESP32-STATION-01",
                water_level_cm=18.0,
                recorded_at=timezone.now(),
            )
            payload = await database_sync_to_async(reading_payload)(reading)
            await get_channel_layer().group_send(
                SENSOR_READINGS_GROUP,
                {"type": "reading.created", "reading": payload},
            )
            message = await communicator.receive_json_from(timeout=3)
            await communicator.disconnect()
            return True, message

        connected, message = async_to_sync(flow)()
        self.assertTrue(connected)
        self.assertEqual(message["type"], "reading")
        self.assertEqual(message["reading"]["device_id"], "ESP32-STATION-01")
        self.assertEqual(message["reading"]["water_level_cm"], 18.0)

    def test_consumer_forwards_a_reading_event(self):
        async def flow():
            consumer = ReadingConsumer()
            sent = []

            async def send(text_data=None, **kwargs):
                sent.append(text_data)

            consumer.send = send
            await consumer.reading_created(
                {
                    "type": "reading.created",
                    "reading": {"id": 7, "device_id": "ESP32-STATION-01", "water_level_cm": 4.0},
                }
            )
            return sent

        body = json.loads(async_to_sync(flow)()[0])
        self.assertEqual(body["type"], "reading")
        self.assertEqual(body["reading"]["device_id"], "ESP32-STATION-01")
        self.assertEqual(body["reading"]["water_level_cm"], 4.0)

    def test_socket_rejects_a_missing_or_bad_token(self):
        async def closed(path):
            communicator = WebsocketCommunicator(application, path)
            connected, _ = await communicator.connect()
            return connected

        for path in ("/ws/readings/", "/ws/readings/?token=not-a-jwt"):
            self.assertFalse(async_to_sync(closed)(path))

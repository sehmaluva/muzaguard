"""Push a stored reading to dashboards connected on the readings socket."""

import json
import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from rest_framework.renderers import JSONRenderer

from apps.sensors.serializers import SensorReadingSerializer

logger = logging.getLogger(__name__)

SENSOR_READINGS_GROUP = "sensor-readings"


def reading_payload(reading):
    rendered = JSONRenderer().render(SensorReadingSerializer(reading).data)
    return json.loads(rendered)


def broadcast_reading(reading):
    """Fan out one reading. A broker problem must not fail the HTTP ingest."""

    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            SENSOR_READINGS_GROUP,
            {"type": "reading.created", "reading": reading_payload(reading)},
        )
    except Exception:
        logger.exception("sensor reading broadcast failed for %s", reading.device_id)

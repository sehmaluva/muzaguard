"""Create one labelled simulated station. Never runs on migrate or startup."""

from datetime import timedelta

from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.monitoring.identity import hash_node_key
from apps.monitoring.models import MonitoringNode
from apps.sensors.models import SensorReading

# Not a credential for a real station. It only matches the simulated row.
DEMO_NODE_KEY = "simulated-demo-only"

# Synthetic map sample near the study district. Not a surveyed gauge, and not
# the old firmware placeholder coordinate.
DEMO_LAT = -16.35
DEMO_LNG = 31.15


class Command(BaseCommand):
    help = "Create one simulated station for a map demo. Refuses to run without --confirm-simulated."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm-simulated",
            action="store_true",
            help="Required. Confirms this station is fake and must stay off the SMS path.",
        )

    def handle(self, *args, **options):
        if not options["confirm_simulated"]:
            raise CommandError(
                "Refusing to seed. Re-run with --confirm-simulated. "
                "This command is not part of startup, migrate, or the physical-node demo."
            )
        now = timezone.now()
        node, _created = MonitoringNode.objects.update_or_create(
            device_id="SIMULATED-DEMO-01",
            defaults={
                "name": "SIMULATED demo node",
                "ward": "",
                "village": "",
                "is_simulated": True,
                "node_key_hash": hash_node_key(DEMO_NODE_KEY),
                "hardware_note": "Synthetic station. Not the physical ESP32. Not used for SMS.",
            },
        )
        if not SensorReading.objects.filter(device_id=node.device_id).exists():
            for minutes_ago, level in ((30, 40.0), (15, 41.0)):
                SensorReading.objects.create(
                    device_id=node.device_id,
                    location=Point(DEMO_LNG, DEMO_LAT, srid=4326),
                    water_level_cm=level,
                    is_simulated=True,
                    gps_status=SensorReading.GPS_FIX,
                    gps_fix_at=now - timedelta(minutes=minutes_ago),
                    gps_satellite_count=8,
                    data_quality_flags={"gps_fix": True, "gps_fix_stale": False, "satellites": 8},
                    recorded_at=now - timedelta(minutes=minutes_ago),
                )
        self.stdout.write(
            "Seeded SIMULATED-DEMO-01. It is labelled simulated, has no ward, and cannot send SMS. "
            "The physical node is unchanged."
        )

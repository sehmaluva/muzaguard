from django.core.management.base import BaseCommand, CommandError

from apps.alerts.registration import WARD_CHOICES
from apps.monitoring.identity import HARDWARE_NOTE, hash_node_key
from apps.monitoring.models import MonitoringNode

_WARDS = {key for key, _label in WARD_CHOICES}


class Command(BaseCommand):
    help = (
        "Register one station and, optionally, its own key. "
        "The key is stored only as a hash and is not printed."
    )

    def add_arguments(self, parser):
        parser.add_argument("--device-id", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--ward", default="")
        parser.add_argument("--village", default="")
        parser.add_argument(
            "--node-key",
            default="",
            help="Per-station secret. Leave empty to keep the shared device key path.",
        )

    def handle(self, *args, **options):
        device_id = (options["device_id"] or "").strip()
        if not device_id or len(device_id) > 100:
            raise CommandError("device-id must be 1 to 100 characters.")
        ward = (options["ward"] or "").strip()
        if ward and ward not in _WARDS:
            raise CommandError(f"ward must be empty or one of: {', '.join(sorted(_WARDS))}.")
        node_key = (options["node_key"] or "").strip()
        if node_key and len(node_key) < 8:
            raise CommandError("node-key must be at least 8 characters, or omitted.")
        village = (options["village"] or "").strip()
        name = (options["name"] or "").strip() or device_id
        node, created = MonitoringNode.objects.get_or_create(
            device_id=device_id,
            defaults={
                "name": name,
                "ward": ward,
                "village": village,
                "is_simulated": False,
                "hardware_note": HARDWARE_NOTE,
            },
        )
        node.name = name
        node.ward = ward
        node.village = village
        node.is_simulated = False
        if node_key:
            node.node_key_hash = hash_node_key(node_key)
        if not node.hardware_note:
            node.hardware_note = HARDWARE_NOTE
        node.save()
        verb = "Registered" if created else "Updated"
        key_note = "Per-station key stored as a hash." if node_key else "No per-station key. The shared device key still applies."
        self.stdout.write(f"{verb} {node.device_id}. Ward: {ward or 'unset'}. {key_note}")

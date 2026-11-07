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
        parser.add_argument(
            "--ward",
            default="",
            help="Optional. A new real station uses Chadereka Ward 1 when this is omitted. An existing explicit other ward is not cleared.",
        )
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
        from apps.alerts.registration import match_ward
        from apps.alerts.site import PROJECT_WARD

        supplied = "ward" in options and options["ward"] not in (None, "")
        raw_ward = (options["ward"] or "").strip()
        ward = match_ward(raw_ward) if raw_ward else ""
        if raw_ward and not ward:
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
                "ward": ward or PROJECT_WARD,
                "village": village,
                "is_simulated": False,
                "hardware_note": HARDWARE_NOTE,
            },
        )
        node.name = name
        if created:
            node.ward = ward or PROJECT_WARD
        elif supplied:
            node.ward = ward
        node.village = village or node.village
        if node_key:
            node.node_key_hash = hash_node_key(node_key)
        if not node.hardware_note:
            node.hardware_note = HARDWARE_NOTE
        node.save()
        verb = "Registered" if created else "Updated"
        key_note = "Per-station key stored as a hash." if node_key else "No per-station key. The shared device key still applies."
        self.stdout.write(f"{verb} {node.device_id}. Ward: {node.ward or 'unset'}. {key_note}")

"""Bind a sensor post to one station without letting it claim another."""

import hashlib
import secrets

from django.db import IntegrityError

from apps.monitoring.models import MonitoringNode

HARDWARE_NOTE = (
    "GPS module model and wiring are not verified. "
    "A position is stored only when the node reports a real fix."
)


def hash_node_key(raw: str) -> str:
    return hashlib.sha256(raw.strip().encode("utf-8")).hexdigest()


def bind_node_for_submission(device_id: str, node_key: str):
    """Return ``(node, error)``.

    ``error`` is safe to return to the device. It does not include the key.
    """

    presented = (node_key or "").strip()
    node = MonitoringNode.objects.filter(device_id=device_id).first()

    if presented:
        digest = hash_node_key(presented)
        if node is None or not node.node_key_hash or not secrets.compare_digest(node.node_key_hash, digest):
            return None, "The node key does not match this station."
        return node, None

    if node is not None and node.node_key_hash:
        return None, "This station has its own key. The shared device key cannot post as it."

    if node is None:
        try:
            from apps.alerts.site import PROJECT_WARD

            node = MonitoringNode.objects.create(
                device_id=device_id,
                name=device_id,
                is_simulated=False,
                ward=PROJECT_WARD,
                village="",
                hardware_note=HARDWARE_NOTE,
            )
        except IntegrityError:
            node = MonitoringNode.objects.get(device_id=device_id)
    return node, None

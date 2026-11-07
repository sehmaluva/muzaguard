from django.db import models

from apps.alerts.registration import WARD_CHOICES


class MonitoringNode(models.Model):
    """One physical or explicitly simulated station.

    Ward is blank until a coordinator sets it. A blank ward is not Ward 1.
    ``node_key_hash`` is empty until a per-station key is registered. The
    shared device API key can still post for a station that has no key of its
    own, which is how the current ESP32 keeps working before it is reflashed.
    A station that has a key cannot be written with the shared key alone, and
    a key cannot post under a different device id.
    """

    device_id = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=150, blank=True, default="")
    ward = models.CharField(max_length=32, choices=WARD_CHOICES, blank=True, default="")
    village = models.CharField(max_length=100, blank=True, default="")
    is_simulated = models.BooleanField(default=False, db_index=True)
    node_key_hash = models.CharField(max_length=64, null=True, blank=True, unique=True)
    hardware_note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["device_id"]

    def __str__(self):
        label = self.name or self.device_id
        if self.is_simulated:
            return f"{label} (simulated)"
        return label

from django.db import models

from apps.alerts.registration import WARD_CHOICES


class MonitoringNode(models.Model):
    """One physical or explicitly simulated station.

    A blank ward on a real station means Chadereka Ward 1, the only project
    site. An explicit other ward is not overwritten. A simulated station is
    not given the live recipient list.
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
    # Indoor bucket. Field stations stay on the rate-of-rise rule only.
    indoor_demo = models.BooleanField(default=False)
    demo_height_cm = models.FloatField(default=30)
    demo_watch_cm = models.FloatField(default=10)
    demo_danger_cm = models.FloatField(default=5)
    # Short look-back so a pour during a demo is not diluted by an hour of flat water.
    demo_rate_window_minutes = models.FloatField(default=2)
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

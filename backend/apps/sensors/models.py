from django.contrib.gis.db import models


class SensorReading(models.Model):
    GPS_FIX = "fix"
    GPS_STALE = "stale"
    GPS_NO_FIX = "no_fix"
    GPS_UNSPECIFIED = "unspecified"
    GPS_STATUS_CHOICES = (
        (GPS_FIX, "Live fix"),
        (GPS_STALE, "Last known fix"),
        (GPS_NO_FIX, "No fix"),
        (GPS_UNSPECIFIED, "Stored before GPS validity was recorded"),
    )

    device_id = models.CharField(max_length=100, db_index=True)
    # Null when the node has no fix. A missing fix is not stored as (0, 0).
    location = models.PointField(srid=4326, null=True, blank=True)
    gps_status = models.CharField(
        max_length=16,
        choices=GPS_STATUS_CHOICES,
        default=GPS_UNSPECIFIED,
    )
    gps_fix_at = models.DateTimeField(null=True, blank=True)
    gps_satellite_count = models.PositiveSmallIntegerField(null=True, blank=True)
    water_level_cm = models.FloatField(null=True, blank=True)
    rainfall_mm = models.FloatField(null=True, blank=True)
    # Wet/dry plate. Null when the sketch did not say. Not millimetres of rain.
    rain_detected = models.BooleanField(null=True, blank=True)
    # Local buzzer. Null when the sketch did not say.
    buzzer_active = models.BooleanField(null=True, blank=True)
    temperature_c = models.FloatField(null=True, blank=True)
    humidity_pct = models.FloatField(null=True, blank=True)
    soil_moisture_pct = models.FloatField(null=True, blank=True)
    battery_voltage = models.FloatField(null=True, blank=True)
    is_simulated = models.BooleanField(default=True)
    data_quality_flags = models.JSONField(default=dict)
    recorded_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["device_id", "recorded_at"])]
        ordering = ["-recorded_at", "-created_at"]

    def __str__(self):
        return f"{self.device_id} @ {self.recorded_at.isoformat()}"

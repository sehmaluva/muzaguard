from django.contrib.gis.db import models


class SensorReading(models.Model):
    device_id = models.CharField(max_length=100, db_index=True)
    location = models.PointField(srid=4326)
    water_level_cm = models.FloatField(null=True, blank=True)
    rainfall_mm = models.FloatField(null=True, blank=True)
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

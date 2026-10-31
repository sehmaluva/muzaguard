from django.db import models


class RiskAssessment(models.Model):
    """Snapshot of the rate-of-rise decision taken when a reading is received.

    ``created_at`` is the assessment time used for reading-to-dashboard latency.
    ``reading_received_at`` copies the sensor row's server receipt time.
    """

    device_id = models.CharField(max_length=100, db_index=True)
    reading = models.ForeignKey(
        "sensors.SensorReading",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="risk_assessments",
    )
    reading_received_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=32)
    sensor_risk_level = models.CharField(max_length=16, blank=True, default="")
    risk_level = models.CharField(max_length=16, blank=True, default="")
    rate_cm_per_min = models.FloatField(null=True, blank=True)
    window_minutes = models.FloatField(null=True, blank=True)
    elapsed_minutes = models.FloatField(null=True, blank=True)
    confidence = models.FloatField(null=True, blank=True)
    max_gap_minutes = models.FloatField(null=True, blank=True)
    explanation = models.TextField(blank=True)
    corroboration_status = models.CharField(max_length=16, default="none")
    corroboration_applied = models.BooleanField(default=False)
    corroboration_reason = models.TextField(blank=True)
    contributing_report_ids = models.JSONField(default=list)
    based_on_reading_ids = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["device_id", "created_at"]),
            models.Index(fields=["device_id", "risk_level"]),
        ]

    def __str__(self):
        return f"{self.device_id} {self.risk_level or self.status} @ {self.created_at}"

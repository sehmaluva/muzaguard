from django.db import models


class Alert(models.Model):
    RISK_LOW = "low"
    RISK_MODERATE = "moderate"
    RISK_HIGH = "high"
    RISK_CHOICES = ((RISK_LOW, "Low"), (RISK_MODERATE, "Moderate"), (RISK_HIGH, "High"))

    FORECAST_ML = "ml_prediction"
    FORECAST_FALLBACK = "fallback"
    FORECAST_UNKNOWN = "unknown"
    FORECAST_STATUS_CHOICES = (
        (FORECAST_ML, "ML prediction"),
        (FORECAST_FALLBACK, "Fallback"),
        (FORECAST_UNKNOWN, "Unknown"),
    )

    CHANNEL_SMS = "sms"
    CHANNEL_USSD = "ussd"
    CHANNEL_CHOICES = ((CHANNEL_SMS, "SMS"), (CHANNEL_USSD, "USSD"))

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_ACKNOWLEDGED = "acknowledged"
    STATUS_ESCALATED = "escalated"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_SENT, "Sent"),
        (STATUS_FAILED, "Failed"),
        (STATUS_ACKNOWLEDGED, "Acknowledged"),
        (STATUS_ESCALATED, "Escalated"),
    )

    device_id = models.CharField(max_length=100, db_index=True)
    risk_level = models.CharField(max_length=16, choices=RISK_CHOICES)
    forecast_status = models.CharField(max_length=32, choices=FORECAST_STATUS_CHOICES)
    confidence = models.FloatField(null=True, blank=True)
    explanation = models.TextField()
    message_sent = models.TextField()
    channel = models.CharField(max_length=8, choices=CHANNEL_CHOICES, default=CHANNEL_SMS)
    recipient_phone = models.CharField(max_length=32)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    sandbox_message_id = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["device_id"]),
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.device_id} {self.risk_level} alert to {self.recipient_phone}"


class AlertRecipient(models.Model):
    ROLE_PRIMARY = "primary"
    ROLE_SECONDARY = "secondary"
    ROLE_CHOICES = ((ROLE_PRIMARY, "Primary"), (ROLE_SECONDARY, "Secondary"))

    name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=32, unique=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["role", "name", "pk"]

    def __str__(self):
        return f"{self.name} ({self.role})"

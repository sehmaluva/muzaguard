from django.conf import settings
from django.db import models


class Alert(models.Model):
    RISK_LOW = "low"
    RISK_MODERATE = "moderate"
    RISK_HIGH = "high"
    RISK_CHOICES = ((RISK_LOW, "Low"), (RISK_MODERATE, "Moderate"), (RISK_HIGH, "High"))

    FORECAST_ML = "ml_prediction"
    FORECAST_FALLBACK = "fallback"
    FORECAST_RATE = "rate_of_rise"
    FORECAST_UNKNOWN = "unknown"
    FORECAST_STATUS_CHOICES = (
        (FORECAST_RATE, "Rate of rise"),
        (FORECAST_ML, "ML prediction"),
        (FORECAST_FALLBACK, "Fallback"),
        (FORECAST_UNKNOWN, "Unknown"),
    )

    CHANNEL_SMS = "sms"
    CHANNEL_USSD = "ussd"
    CHANNEL_WHATSAPP = "whatsapp"
    CHANNEL_CHOICES = (
        (CHANNEL_SMS, "SMS"),
        (CHANNEL_USSD, "USSD"),
        (CHANNEL_WHATSAPP, "WhatsApp"),
    )

    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_ACKNOWLEDGED = "acknowledged"
    STATUS_ESCALATED = "escalated"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending approval"),
        (STATUS_SENT, "Sent"),
        (STATUS_FAILED, "Failed"),
        (STATUS_ACKNOWLEDGED, "Acknowledged"),
        (STATUS_ESCALATED, "Escalated"),
        (STATUS_REJECTED, "Rejected"),
    )

    device_id = models.CharField(max_length=100, db_index=True)
    risk_level = models.CharField(max_length=16, choices=RISK_CHOICES)
    forecast_status = models.CharField(max_length=32, choices=FORECAST_STATUS_CHOICES)
    confidence = models.FloatField(null=True, blank=True)
    explanation = models.TextField()
    message_sent = models.TextField()
    message_shona = models.TextField(blank=True)
    message_english = models.TextField(blank=True)
    channel = models.CharField(max_length=8, choices=CHANNEL_CHOICES, default=CHANNEL_SMS)
    recipient_phone = models.CharField(max_length=32, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    sandbox_message_id = models.CharField(max_length=255, null=True, blank=True)
    approval_reason = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_alerts",
    )
    reading = models.ForeignKey(
        "sensors.SensorReading",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="alerts",
    )
    assessment = models.ForeignKey(
        "forecasting.RiskAssessment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="alerts",
    )
    reading_received_at = models.DateTimeField(null=True, blank=True)
    assessment_created_at = models.DateTimeField(null=True, blank=True)
    breach_detected_at = models.DateTimeField(null=True, blank=True)
    queued_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    escalated_at = models.DateTimeField(null=True, blank=True)
    total_recipients = models.PositiveIntegerField(default=0)
    succeeded_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["device_id"]),
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.device_id} {self.risk_level} alert ({self.status}) - {self.total_recipients} recipients"


class AlertDelivery(models.Model):
    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_PENDING, "Pending"),
        (STATUS_SENT, "Sent"),
        (STATUS_FAILED, "Failed"),
    )

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="deliveries")
    recipient_phone = models.CharField(max_length=32, db_index=True)
    recipient_name = models.CharField(max_length=150, blank=True)
    channel = models.CharField(max_length=16, default="sms")
    language = models.CharField(max_length=8, default="en")
    message_text = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    sandbox_message_id = models.CharField(max_length=255, null=True, blank=True)
    error_message = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-created_at"]
        indexes = [
            models.Index(fields=["alert", "status"]),
            models.Index(fields=["recipient_phone"]),
        ]

    def __str__(self):
        return f"{self.recipient_phone} ({self.channel}) - {self.status}"

    def save(self, *args, **kwargs):
        if self.error_message:
            from .sanitizer import sanitize_error
            self.error_message = sanitize_error(self.error_message)
        super().save(*args, **kwargs)


class AlertRecipient(models.Model):
    ROLE_PRIMARY = "primary"
    ROLE_SECONDARY = "secondary"
    ROLE_COMMUNITY = "community"
    ROLE_CHOICES = (
        (ROLE_PRIMARY, "Primary Coordinator"),
        (ROLE_SECONDARY, "Secondary Escalation"),
        (ROLE_COMMUNITY, "Community Resident"),
    )

    CHANNEL_SMS = "sms"
    CHANNEL_WHATSAPP = "whatsapp"
    CHANNEL_BOTH = "both"
    CHANNEL_CHOICES = (
        (CHANNEL_SMS, "SMS"),
        (CHANNEL_WHATSAPP, "WhatsApp"),
        (CHANNEL_BOTH, "Both SMS & WhatsApp"),
    )

    LANG_ENGLISH = "en"
    LANG_SHONA = "sn"
    LANG_CHOICES = (
        (LANG_ENGLISH, "English"),
        (LANG_SHONA, "Shona"),
    )

    REG_USSD = "ussd"
    REG_SMS = "sms"
    REG_WHATSAPP = "whatsapp"
    REG_WEB = "web"
    REG_CHOICES = (
        (REG_USSD, "USSD"),
        (REG_SMS, "SMS"),
        (REG_WHATSAPP, "WhatsApp"),
        (REG_WEB, "Web / Admin"),
    )

    name = models.CharField(max_length=150, blank=True, default="Community Resident")
    phone_number = models.CharField(max_length=32, unique=True, db_index=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_COMMUNITY)
    preferred_channel = models.CharField(max_length=16, choices=CHANNEL_CHOICES, default=CHANNEL_SMS)
    preferred_language = models.CharField(max_length=8, choices=LANG_CHOICES, default=LANG_ENGLISH)
    registered_via = models.CharField(max_length=16, choices=REG_CHOICES, default=REG_WEB)
    village = models.CharField(max_length=100, blank=True, default="Chadereka Ward 1")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    class Meta:
        ordering = ["role", "name", "pk"]

    def __str__(self):
        return f"{self.name} ({self.phone_number} - {self.role})"

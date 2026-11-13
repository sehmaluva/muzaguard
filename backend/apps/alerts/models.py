from django.conf import settings
from django.db import models

from apps.alerts.registration import (
    COMMUNITY_ROLE_CHOICES,
    STATUS_COMPLETE,
    STATUS_IN_PROGRESS,
    STEP_CONSENT,
    STEP_DONE,
    STEP_LANGUAGE,
    STEP_NAME,
    STEP_ROLE,
    STEP_VILLAGE,
    STEP_WARD,
    WARD_CHOICES,
)
from apps.core.phone_crypto import (
    decrypt_phone,
    encrypt_phone,
    hash_phone,
    mask_stored_phone,
    require_e164,
)
from apps.core.phone_lookup import phone_lookup_manager


class Alert(models.Model):
    RISK_LOW = "low"
    RISK_NORMAL = "normal"
    RISK_WATCH = "watch"
    RISK_WARNING = "warning"
    RISK_EMERGENCY = "emergency"
    RISK_MODERATE = "moderate"
    RISK_HIGH = "high"
    RISK_CHOICES = (
        (RISK_NORMAL, "Normal"),
        (RISK_WATCH, "Watch"),
        (RISK_WARNING, "Warning"),
        (RISK_EMERGENCY, "Emergency"),
        (RISK_LOW, "Low"),
        (RISK_MODERATE, "Moderate"),
        (RISK_HIGH, "High"),
    )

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
    recipient_phone_ciphertext = models.TextField(blank=True, default="")
    recipient_phone_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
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
    # Staff attention is separate from public approval. Blank on older rows.
    ATTENTION_UNACKNOWLEDGED = "unacknowledged"
    ATTENTION_ACKNOWLEDGED = "acknowledged"
    ATTENTION_ESCALATED = "escalated"
    ATTENTION_UNROUTED = "unrouted"
    ATTENTION_CHOICES = (
        (ATTENTION_UNACKNOWLEDGED, "Waiting for acknowledgement"),
        (ATTENTION_ACKNOWLEDGED, "Acknowledged, approval still required"),
        (ATTENTION_ESCALATED, "Backup notified, approval still required"),
        (ATTENTION_UNROUTED, "No duty contact configured"),
    )
    attention_status = models.CharField(max_length=20, blank=True, default="", choices=ATTENTION_CHOICES)
    attention_version = models.PositiveIntegerField(default=1)
    attention_acknowledged_at = models.DateTimeField(null=True, blank=True)
    attention_acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="acknowledged_alert_attention",
    )
    attention_escalated_at = models.DateTimeField(null=True, blank=True)
    routing_note = models.TextField(blank=True, default="")

    objects = phone_lookup_manager({"recipient_phone": "recipient_phone_hash"})

    class Meta:
        indexes = [
            models.Index(fields=["device_id"]),
            models.Index(fields=["status"]),
            models.Index(fields=["created_at"]),
        ]
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.device_id} {self.risk_level} alert ({self.status}) - {self.total_recipients} recipients"

    @property
    def recipient_phone(self) -> str:
        """Decrypted E.164 for the messaging layer. Do not serialize."""
        if not self.recipient_phone_ciphertext:
            return ""
        try:
            return decrypt_phone(self.recipient_phone_ciphertext)
        except Exception:
            return ""

    @recipient_phone.setter
    def recipient_phone(self, value: str):
        if not value:
            self.recipient_phone_ciphertext = ""
            self.recipient_phone_hash = ""
            return
        normalized = require_e164(value)
        self.recipient_phone_ciphertext = encrypt_phone(normalized)
        self.recipient_phone_hash = hash_phone(normalized)

    @property
    def phone_masked(self) -> str:
        return mask_stored_phone(self.recipient_phone_ciphertext)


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
    recipient_phone_ciphertext = models.TextField(blank=True, default="")
    recipient_phone_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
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
        ]

    objects = phone_lookup_manager({"recipient_phone": "recipient_phone_hash"})

    def __str__(self):
        masked = self.phone_masked or "unknown"
        return f"{masked} ({self.channel}) - {self.status}"

    @property
    def recipient_phone(self) -> str:
        """Decrypted E.164 for a retry send. Do not serialize or log."""
        if not self.recipient_phone_ciphertext:
            return ""
        try:
            return decrypt_phone(self.recipient_phone_ciphertext)
        except Exception:
            return ""

    @recipient_phone.setter
    def recipient_phone(self, value: str):
        if not value:
            self.recipient_phone_ciphertext = ""
            self.recipient_phone_hash = ""
            return
        normalized = require_e164(value)
        self.recipient_phone_ciphertext = encrypt_phone(normalized)
        self.recipient_phone_hash = hash_phone(normalized)

    @property
    def phone_masked(self) -> str:
        return mask_stored_phone(self.recipient_phone_ciphertext)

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

    STATUS_IN_PROGRESS = STATUS_IN_PROGRESS
    STATUS_COMPLETE = STATUS_COMPLETE
    STATUS_CHOICES = (
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_COMPLETE, "Complete"),
    )

    STEP_LANGUAGE = STEP_LANGUAGE
    STEP_NAME = STEP_NAME
    STEP_WARD = STEP_WARD
    STEP_VILLAGE = STEP_VILLAGE
    STEP_ROLE = STEP_ROLE
    STEP_CONSENT = STEP_CONSENT
    STEP_DONE = STEP_DONE
    STEP_CHOICES = (
        (STEP_LANGUAGE, "Language"),
        (STEP_NAME, "Full name"),
        (STEP_WARD, "Ward"),
        (STEP_VILLAGE, "Village"),
        (STEP_ROLE, "Community role"),
        (STEP_CONSENT, "Privacy consent"),
        (STEP_DONE, "Done"),
    )

    name = models.CharField(max_length=150, blank=True, default="Community Resident")
    phone_ciphertext = models.TextField(blank=True, default="")
    phone_hash = models.CharField(max_length=64, unique=True, null=True, blank=True)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_COMMUNITY)
    preferred_channel = models.CharField(max_length=16, choices=CHANNEL_CHOICES, default=CHANNEL_SMS)
    preferred_language = models.CharField(max_length=8, choices=LANG_CHOICES, default=LANG_ENGLISH)
    registered_via = models.CharField(max_length=16, choices=REG_CHOICES, default=REG_WEB)
    ward = models.CharField(max_length=32, choices=WARD_CHOICES, blank=True, default="")
    village = models.CharField(max_length=100, blank=True, default="Chadereka Ward 1")
    community_role = models.CharField(
        max_length=32,
        choices=COMMUNITY_ROLE_CHOICES,
        blank=True,
        default="",
        help_text=(
            "Village headman, chief, and IKS provider can file flood signs. "
            "Residents and NGO partners receive warnings only. "
            "Self-registration stores a resident."
        ),
    )
    iks_banned = models.BooleanField(
        default=False,
        help_text="When set, this number cannot file indigenous flood-sign reports.",
    )
    registration_status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_COMPLETE,
        db_index=True,
    )
    registration_step = models.CharField(
        max_length=16,
        choices=STEP_CHOICES,
        blank=True,
        default="",
    )
    consent_at = models.DateTimeField(null=True, blank=True)
    last_inbound_message_id = models.CharField(max_length=128, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, null=True, blank=True)

    objects = phone_lookup_manager({"phone_number": "phone_hash"})

    class Meta:
        ordering = ["role", "name", "pk"]

    def set_phone(self, raw: str) -> str:
        normalized = require_e164(raw)
        self.phone_ciphertext = encrypt_phone(normalized)
        self.phone_hash = hash_phone(normalized)
        return normalized

    @property
    def phone_number(self) -> str:
        """Decrypted E.164 for SMS/WhatsApp send. Do not put this on an API."""
        if not self.phone_ciphertext:
            return ""
        try:
            return decrypt_phone(self.phone_ciphertext)
        except Exception:
            return ""

    @phone_number.setter
    def phone_number(self, value: str):
        if not value:
            self.phone_ciphertext = ""
            self.phone_hash = None
            return
        self.set_phone(value)

    @property
    def phone_masked(self) -> str:
        return mask_stored_phone(self.phone_ciphertext)

    def __str__(self):
        masked = self.phone_masked or "no phone"
        return f"{self.name} ({masked} - {self.role})"


class DutyContact(models.Model):
    """One duty coordinator or one backup for a ward. Admin-configured. Not a public recipient."""

    SLOT_DUTY = "duty"
    SLOT_BACKUP = "backup"
    SLOT_CHOICES = (
        (SLOT_DUTY, "Duty coordinator"),
        (SLOT_BACKUP, "Backup coordinator"),
    )

    ward = models.CharField(max_length=32, choices=WARD_CHOICES)
    slot = models.CharField(max_length=16, choices=SLOT_CHOICES)
    name = models.CharField(max_length=150)
    phone_ciphertext = models.TextField(blank=True, default="")
    phone_hash = models.CharField(max_length=64, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ward", "slot"],
                condition=models.Q(is_active=True),
                name="alerts_one_active_duty_slot",
            )
        ]
        ordering = ["ward", "slot", "pk"]

    def set_phone(self, raw: str) -> str:
        normalized = require_e164(raw)
        self.phone_ciphertext = encrypt_phone(normalized)
        self.phone_hash = hash_phone(normalized)
        return normalized

    @property
    def phone_number(self) -> str:
        if not self.phone_ciphertext:
            return ""
        try:
            return decrypt_phone(self.phone_ciphertext)
        except Exception:
            return ""

    @property
    def phone_masked(self) -> str:
        return mask_stored_phone(self.phone_ciphertext)


class StaffNotice(models.Model):
    """A staff SMS about a pending warning. Provider acceptance is not handset delivery."""

    KIND_DUTY = "duty"
    KIND_BACKUP = "backup"
    KIND_CHOICES = ((KIND_DUTY, "Duty"), (KIND_BACKUP, "Backup"))

    STATUS_ACCEPTED = "accepted"
    STATUS_FAILED = "failed"
    STATUS_SKIPPED = "skipped"
    STATUS_CHOICES = (
        (STATUS_ACCEPTED, "Provider accepted"),
        (STATUS_FAILED, "Failed"),
        (STATUS_SKIPPED, "Not sent"),
    )

    alert = models.ForeignKey(Alert, on_delete=models.CASCADE, related_name="staff_notices")
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    recipient_name = models.CharField(max_length=150, blank=True, default="")
    phone_ciphertext = models.TextField(blank=True, default="")
    phone_hash = models.CharField(max_length=64, blank=True, default="")
    provider_message_id = models.CharField(max_length=255, blank=True, default="")
    accepted_at = models.DateTimeField(null=True, blank=True)
    error_message = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["alert", "kind", "version"],
                name="alerts_one_staff_notice_per_version",
            )
        ]
        ordering = ["-created_at", "-pk"]

    def set_phone(self, raw: str) -> None:
        if not raw:
            self.phone_ciphertext = ""
            self.phone_hash = ""
            return
        normalized = require_e164(raw)
        self.phone_ciphertext = encrypt_phone(normalized)
        self.phone_hash = hash_phone(normalized)


class SmsChannelSettings(models.Model):
    """Which public SMS providers a coordinator approval uses.

    Twilio is the primary path when its environment variables are set.
    Africa's Talking can be turned on as a second send of the same warning.
    """

    PRIMARY_TWILIO = "twilio"
    PRIMARY_AFRICASTALKING = "africastalking"
    PRIMARY_CHOICES = (
        (PRIMARY_TWILIO, "Twilio"),
        (PRIMARY_AFRICASTALKING, "Africa's Talking"),
    )

    primary_provider = models.CharField(
        max_length=32,
        choices=PRIMARY_CHOICES,
        default=PRIMARY_AFRICASTALKING,
    )
    secondary_enabled = models.BooleanField(default=False)

    class Meta:
        verbose_name = "SMS channel settings"

    @classmethod
    def load(cls):
        from django.conf import settings

        configured = bool(
            getattr(settings, "TWILIO_ACCOUNT_SID", "")
            and getattr(settings, "TWILIO_AUTH_TOKEN", "")
            and (
                getattr(settings, "TWILIO_FROM_NUMBER", "")
                or getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "")
            )
        )
        row, _created = cls.objects.get_or_create(
            pk=1,
            defaults={
                "primary_provider": cls.PRIMARY_TWILIO if configured else cls.PRIMARY_AFRICASTALKING,
                "secondary_enabled": False,
            },
        )
        return row


class StationClearance(models.Model):
    """Operator all-clear. Alerts stay quiet until the level returns to normal."""

    device_id = models.CharField(max_length=100, db_index=True)
    cleared_at = models.DateTimeField(auto_now_add=True)
    cleared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="station_clearances",
    )

    class Meta:
        ordering = ["-cleared_at", "-pk"]

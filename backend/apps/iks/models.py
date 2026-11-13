from django.conf import settings
from django.contrib.gis.db import models

from apps.core.phone_crypto import (
    decrypt_phone,
    encrypt_phone,
    hash_phone,
    mask_stored_phone,
    require_e164,
)


class Indicator(models.Model):
    CATEGORY_INSECTS = "insects"
    CATEGORY_PLANTS = "plants"
    CATEGORY_ANIMALS = "animals"
    CATEGORY_WEATHER = "weather"
    CATEGORY_COSMOLOGICAL = "cosmological"
    CATEGORY_CHOICES = (
        ("birds", "Birds"),
        ("sky", "Sky, wind and rain"),
        ("river", "River water"),
        (CATEGORY_INSECTS, "Insects and frogs"),
        (CATEGORY_PLANTS, "Plants and fruit"),
        (CATEGORY_ANIMALS, "Animals"),
        (CATEGORY_WEATHER, "Weather"),
        (CATEGORY_COSMOLOGICAL, "Cosmological signs"),
    )

    code = models.SlugField(max_length=64, unique=True)
    name_en = models.CharField(max_length=160)
    name_sn = models.CharField(max_length=160)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES)
    meaning_en = models.TextField()
    meaning_sn = models.TextField()
    season = models.CharField(max_length=80, blank=True)
    active = models.BooleanField(default=True)
    source_citation = models.TextField(blank=True)
    source_url = models.URLField(max_length=512, blank=True)
    translation_draft = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class IksReport(models.Model):
    SOURCE_USSD = "ussd"
    SOURCE_SMS = "sms"
    SOURCE_FOCAL_PERSON = "focal_person"
    SOURCE_WHATSAPP = "whatsapp"
    SOURCE_CHOICES = (
        (SOURCE_USSD, "USSD"),
        (SOURCE_SMS, "SMS"),
        (SOURCE_FOCAL_PERSON, "Focal person"),
        (SOURCE_WHATSAPP, "WhatsApp"),
    )

    MEDIA_NONE = "none"
    MEDIA_IMAGE = "image"
    MEDIA_AUDIO = "audio"
    MEDIA_CHOICES = (
        (MEDIA_NONE, "None"),
        (MEDIA_IMAGE, "Image / Photo"),
        (MEDIA_AUDIO, "Audio / Voice note"),
    )

    # Null when the words did not match a known sign. The raw text is kept
    # for a coordinator to read. Corroboration ignores these reports.
    indicator = models.ForeignKey(
        Indicator,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="reports",
    )
    matched_indicators = models.ManyToManyField(
        Indicator,
        blank=True,
        related_name="matched_reports",
    )
    source = models.CharField(max_length=32, choices=SOURCE_CHOICES)
    language = models.CharField(max_length=8, blank=True)
    group = models.CharField(max_length=32, blank=True)
    # Copied from the reporter's completed registration. Blank means the
    # report is not tied to a ward and cannot raise a station's level.
    ward = models.CharField(max_length=32, blank=True, default="")
    location = models.PointField(srid=4326)
    reported_at = models.DateTimeField()
    # Provider or form time, only when the sender actually supplied one.
    submitted_at = models.DateTimeField(null=True, blank=True)
    # Voice notes stay out of corroboration until a person classifies them.
    audio_review = models.CharField(max_length=16, blank=True, default="")
    confidence = models.PositiveSmallIntegerField()
    reporter_phone_hash = models.CharField(max_length=64, blank=True, db_index=True)
    reporter_phone_ciphertext = models.TextField(blank=True, default="")
    reporter_phone_legacy_sha256 = models.CharField(max_length=64, blank=True, default="")
    media_type = models.CharField(max_length=16, choices=MEDIA_CHOICES, default=MEDIA_NONE)
    media_url = models.CharField(max_length=512, blank=True)
    media_caption = models.TextField(blank=True)
    media_mime_type = models.CharField(max_length=64, blank=True)
    notes = models.TextField(blank=True)
    raw_message = models.TextField(blank=True)
    # Meta message id (wamid). Null for USSD and focal-person reports.
    # A retried webhook with the same id must not create a second report.
    whatsapp_message_id = models.CharField(
        max_length=255, blank=True, null=True, unique=True
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="iks_reports",
    )
    # Shared read state: the first dashboard user to open the report marks it.
    read_at = models.DateTimeField(null=True, blank=True)
    read_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="iks_reports_marked_read",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reported_at", "-pk"]
        indexes = [
            models.Index(fields=["reported_at"]),
            models.Index(fields=["source"]),
            models.Index(fields=["read_at"]),
        ]

    def set_reporter_phone(self, raw: str) -> str:
        normalized = require_e164(raw)
        self.reporter_phone_ciphertext = encrypt_phone(normalized)
        self.reporter_phone_hash = hash_phone(normalized)
        self.reporter_phone_legacy_sha256 = ""
        return normalized

    @property
    def reporter_phone(self) -> str:
        """Decrypted E.164. Server-side only; do not serialize."""
        if not self.reporter_phone_ciphertext:
            return ""
        try:
            return decrypt_phone(self.reporter_phone_ciphertext)
        except Exception:
            return ""

    @property
    def phone_masked(self) -> str:
        return mask_stored_phone(self.reporter_phone_ciphertext)

    @property
    def is_classified(self) -> bool:
        return self.indicator_id is not None

    def __str__(self):
        code = self.indicator.code if self.indicator_id else "unclassified"
        return f"{code} via {self.source}"


class IksMedia(models.Model):
    """Photo or voice note stored in the database, not on the app disk.

    Render's filesystem is ephemeral, so ``data`` is a binary column. The
    dashboard reads it through an authenticated view. There is no public URL.
    """

    KIND_IMAGE = "image"
    KIND_AUDIO = "audio"
    KIND_CHOICES = (
        (KIND_IMAGE, "Image / Photo"),
        (KIND_AUDIO, "Audio / Voice note"),
    )

    report = models.ForeignKey(IksReport, on_delete=models.CASCADE, related_name="media_files")
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    content_type = models.CharField(max_length=128)
    filename = models.CharField(max_length=255, blank=True)
    size = models.PositiveIntegerField()
    data = models.BinaryField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"{self.kind} for report {self.report_id}"


class MenuConversation(models.Model):
    """One shared language profile, separate USSD replay and WhatsApp state."""
    recipient = models.OneToOneField("alerts.AlertRecipient", on_delete=models.CASCADE)
    language_known = models.BooleanField(default=False)
    state = models.JSONField(default=dict)
    ussd_language = models.CharField(max_length=8, blank=True)
    ussd_session_id = models.CharField(max_length=128, blank=True)
    ussd_token = models.CharField(max_length=64, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class MenuReceipt(models.Model):
    """Provider retry deduplication, including the final USSD confirmation."""
    key = models.CharField(max_length=255, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

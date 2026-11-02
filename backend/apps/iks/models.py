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
        (CATEGORY_INSECTS, "Insects"),
        (CATEGORY_PLANTS, "Plant phenology"),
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

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class IksReport(models.Model):
    SOURCE_USSD = "ussd"
    SOURCE_FOCAL_PERSON = "focal_person"
    SOURCE_WHATSAPP = "whatsapp"
    SOURCE_CHOICES = (
        (SOURCE_USSD, "USSD"),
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

    indicator = models.ForeignKey(Indicator, on_delete=models.PROTECT, related_name="reports")
    source = models.CharField(max_length=32, choices=SOURCE_CHOICES)
    location = models.PointField(srid=4326)
    reported_at = models.DateTimeField()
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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reported_at", "-pk"]
        indexes = [
            models.Index(fields=["reported_at"]),
            models.Index(fields=["source"]),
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

    def __str__(self):
        return f"{self.indicator.code} via {self.source}"

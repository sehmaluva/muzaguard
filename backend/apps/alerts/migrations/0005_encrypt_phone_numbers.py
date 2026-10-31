"""Encrypt recipient and delivery phone numbers.

Existing plaintext is normalised to E.164 (Zimbabwe numbers gain +263),
encrypted with Fernet, and indexed by HMAC-SHA256. The plaintext column is
then dropped.

Rows that cannot be migrated are deactivated and left without a phone:
- values that are not phone numbers
- plain SHA-256 digests (not expected on recipients; they are not reversible)
- a second row that normalises to a number already kept (lowest id wins)

This data step is not reversed into plaintext.
"""

import logging

from django.db import migrations, models

logger = logging.getLogger(__name__)


def _apply_stored_phone(row, raw, seen):
    from apps.core.phone_crypto import plan_legacy_phone

    plan = plan_legacy_phone(raw, seen_hashes=seen)
    if plan.status == "migrated":
        return plan.ciphertext, plan.keyed_hash, plan.status, True
    keep_active = plan.status == "empty"
    stored_hash = "" if seen is None else None
    return "", stored_hash, plan.status, keep_active


def encrypt_existing_phones(apps, schema_editor):
    Recipient = apps.get_model("alerts", "AlertRecipient")
    Alert = apps.get_model("alerts", "Alert")
    Delivery = apps.get_model("alerts", "AlertDelivery")

    seen = set()
    counts = {"migrated": 0, "duplicate": 0, "invalid": 0, "unmigrated_sha256": 0, "empty": 0}
    for row in Recipient.objects.all().order_by("pk").iterator():
        ciphertext, digest, status, keep_active = _apply_stored_phone(row, row.phone_number, seen)
        counts[status] = counts.get(status, 0) + 1
        row.phone_ciphertext = ciphertext
        row.phone_hash = digest or None
        if not keep_active:
            row.is_active = False
        row.save(update_fields=["phone_ciphertext", "phone_hash", "is_active"])

    alert_counts = {"migrated": 0, "invalid": 0, "unmigrated_sha256": 0, "empty": 0, "duplicate": 0}
    for row in Alert.objects.all().iterator():
        ciphertext, digest, status, _keep = _apply_stored_phone(row, row.recipient_phone, None)
        alert_counts[status] = alert_counts.get(status, 0) + 1
        row.recipient_phone_ciphertext = ciphertext
        row.recipient_phone_hash = digest or ""
        row.save(update_fields=["recipient_phone_ciphertext", "recipient_phone_hash"])

    delivery_counts = {"migrated": 0, "invalid": 0, "unmigrated_sha256": 0, "empty": 0, "duplicate": 0}
    for row in Delivery.objects.all().iterator():
        ciphertext, digest, status, _keep = _apply_stored_phone(row, row.recipient_phone, None)
        delivery_counts[status] = delivery_counts.get(status, 0) + 1
        row.recipient_phone_ciphertext = ciphertext
        row.recipient_phone_hash = digest or ""
        row.save(update_fields=["recipient_phone_ciphertext", "recipient_phone_hash"])

    logger.info(
        "Recipient phone migration: %(migrated)s encrypted, %(duplicate)s duplicates deactivated, "
        "%(invalid)s invalid dropped, %(unmigrated_sha256)s one-way hashes dropped, %(empty)s empty.",
        counts,
    )
    logger.info(
        "Alert phone migration: %(migrated)s encrypted, %(invalid)s invalid dropped, "
        "%(unmigrated_sha256)s one-way hashes dropped, %(empty)s empty.",
        alert_counts,
    )
    logger.info(
        "Delivery phone migration: %(migrated)s encrypted, %(invalid)s invalid dropped, "
        "%(unmigrated_sha256)s one-way hashes dropped, %(empty)s empty.",
        delivery_counts,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0004_alert_delivery_and_counts"),
    ]

    operations = [
        migrations.AddField(
            model_name="alert",
            name="recipient_phone_ciphertext",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="alert",
            name="recipient_phone_hash",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="alertdelivery",
            name="recipient_phone_ciphertext",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="alertdelivery",
            name="recipient_phone_hash",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="phone_ciphertext",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="phone_hash",
            field=models.CharField(blank=True, max_length=64, null=True),
        ),
        migrations.RunPython(encrypt_existing_phones, migrations.RunPython.noop),
        migrations.RemoveIndex(
            model_name="alertdelivery",
            name="alerts_alert_recipie_9f430b_idx",
        ),
        migrations.RenameIndex(
            model_name="alertdelivery",
            old_name="alerts_alert_alert_i_a22e8a_idx",
            new_name="alerts_aler_alert_i_50d7bc_idx",
        ),
        migrations.RemoveField(model_name="alert", name="recipient_phone"),
        migrations.RemoveField(model_name="alertdelivery", name="recipient_phone"),
        migrations.RemoveField(model_name="alertrecipient", name="phone_number"),
        migrations.AlterField(
            model_name="alertrecipient",
            name="phone_hash",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
    ]

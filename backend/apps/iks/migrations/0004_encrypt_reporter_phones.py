"""Move reporter phone storage off plain SHA-256 where that is possible.

Plaintext values (if any were stored in reporter_phone_hash) are encrypted
and replaced with an HMAC-SHA256 of the normalised E.164 number.

A 64-character hex digest is the historical plain SHA-256 of the digits.
That digest cannot be reversed, so it is copied to
reporter_phone_legacy_sha256 and the keyed hash is cleared. Those reports
cannot be matched to an inbound number. New reports store ciphertext plus
the keyed hash only.
"""

import logging

from django.db import migrations, models

logger = logging.getLogger(__name__)


def encrypt_reporter_phones(apps, schema_editor):
    Report = apps.get_model("iks", "IksReport")
    counts = {"migrated": 0, "unmigrated_sha256": 0, "invalid": 0, "empty": 0, "duplicate": 0}
    for row in Report.objects.all().iterator():
        from apps.core.phone_crypto import plan_legacy_phone

        plan = plan_legacy_phone(row.reporter_phone_hash)
        counts[plan.status] = counts.get(plan.status, 0) + 1
        if plan.status == "migrated":
            row.reporter_phone_ciphertext = plan.ciphertext
            row.reporter_phone_hash = plan.keyed_hash
            row.reporter_phone_legacy_sha256 = ""
        elif plan.status == "unmigrated_sha256":
            row.reporter_phone_ciphertext = ""
            row.reporter_phone_hash = ""
            row.reporter_phone_legacy_sha256 = plan.legacy_sha256
        else:
            row.reporter_phone_ciphertext = ""
            row.reporter_phone_hash = ""
            row.reporter_phone_legacy_sha256 = ""
        row.save(
            update_fields=[
                "reporter_phone_ciphertext",
                "reporter_phone_hash",
                "reporter_phone_legacy_sha256",
            ]
        )
    logger.info(
        "Reporter phone migration: %(migrated)s encrypted, "
        "%(unmigrated_sha256)s plain SHA-256 digests kept as legacy (not reversible), "
        "%(invalid)s invalid dropped, %(empty)s empty.",
        counts,
    )


class Migration(migrations.Migration):

    dependencies = [
        ("iks", "0003_iksreport_media_caption_iksreport_media_mime_type_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="iksreport",
            name="reporter_phone_ciphertext",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.AddField(
            model_name="iksreport",
            name="reporter_phone_legacy_sha256",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.RunPython(encrypt_reporter_phones, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="iksreport",
            name="reporter_phone_hash",
            field=models.CharField(blank=True, db_index=True, max_length=64),
        ),
    ]

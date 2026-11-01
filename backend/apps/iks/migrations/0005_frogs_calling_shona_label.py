"""Rename the frogs_calling Shona label from Mapurazi to Matatya.

The starter register is seeded by 0002, which has already been applied on
existing databases. This migration updates those rows. Fresh databases pick
up the corrected wording from the register when 0002 runs, so the replace
below is a no-op for them.
"""

from django.db import migrations

OLD_LABEL = "Mapurazi"
NEW_LABEL = "Matatya"
TEXT_FIELDS = ("name_sn", "meaning_sn")


def _replace_label(apps, old, new):
    Indicator = apps.get_model("iks", "Indicator")
    indicator = Indicator.objects.filter(code="frogs_calling").first()
    if indicator is None:
        return
    changed = []
    for field in TEXT_FIELDS:
        value = getattr(indicator, field) or ""
        if old in value:
            setattr(indicator, field, value.replace(old, new))
            changed.append(field)
    if changed:
        indicator.save(update_fields=changed)


def rename_frog_shona_label(apps, schema_editor):
    _replace_label(apps, OLD_LABEL, NEW_LABEL)


def restore_frog_shona_label(apps, schema_editor):
    _replace_label(apps, NEW_LABEL, OLD_LABEL)


class Migration(migrations.Migration):
    dependencies = [
        ("iks", "0004_encrypt_reporter_phones"),
    ]

    operations = [
        migrations.RunPython(rename_frog_shona_label, restore_frog_shona_label),
    ]

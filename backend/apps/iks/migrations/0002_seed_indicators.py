from django.db import migrations


def seed_indicators(apps, schema_editor):
    from apps.iks.registry import INDICATORS

    Indicator = apps.get_model("iks", "Indicator")
    for item in INDICATORS:
        data = dict(item)
        code = data.pop("code")
        Indicator.objects.update_or_create(code=code, defaults=data)


class Migration(migrations.Migration):
    dependencies = [
        ("iks", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_indicators, migrations.RunPython.noop),
    ]

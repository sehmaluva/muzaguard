from django.db import migrations, models


def set_station_profile(apps, schema_editor):
    MonitoringNode = apps.get_model("monitoring", "MonitoringNode")
    MonitoringNode.objects.using(schema_editor.connection.alias).all().update(
        indoor_demo=True,
        demo_height_cm=30,
        demo_watch_cm=10,
        demo_danger_cm=5,
        demo_rate_window_minutes=2,
    )


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0005_demo_rate_window")]

    operations = [
        migrations.AlterField(
            model_name="monitoringnode",
            name="indoor_demo",
            field=models.BooleanField(default=True),
        ),
        # Previous per-node values cannot be reconstructed on reversal.
        migrations.RunPython(set_station_profile, migrations.RunPython.noop),
    ]

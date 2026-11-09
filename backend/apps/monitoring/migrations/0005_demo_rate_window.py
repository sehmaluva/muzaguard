from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0004_indoor_demo_profile"),
    ]

    operations = [
        migrations.AddField(
            model_name="monitoringnode",
            name="demo_rate_window_minutes",
            field=models.FloatField(default=2),
        ),
    ]

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0003_chadereka_ward_1_label"),
    ]

    operations = [
        migrations.AddField(
            model_name="monitoringnode",
            name="indoor_demo",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="monitoringnode",
            name="demo_height_cm",
            field=models.FloatField(default=30),
        ),
        migrations.AddField(
            model_name="monitoringnode",
            name="demo_watch_cm",
            field=models.FloatField(default=10),
        ),
        migrations.AddField(
            model_name="monitoringnode",
            name="demo_danger_cm",
            field=models.FloatField(default=5),
        ),
    ]

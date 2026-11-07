import django.contrib.gis.db.models.fields
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sensors", "0003_sensorreading_humidity_pct_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="sensorreading",
            name="gps_fix_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="sensorreading",
            name="gps_satellite_count",
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="sensorreading",
            name="gps_status",
            field=models.CharField(
                choices=[
                    ("fix", "Live fix"),
                    ("stale", "Last known fix"),
                    ("no_fix", "No fix"),
                    ("unspecified", "Stored before GPS validity was recorded"),
                ],
                default="unspecified",
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="sensorreading",
            name="location",
            field=django.contrib.gis.db.models.fields.PointField(blank=True, null=True, srid=4326),
        ),
    ]

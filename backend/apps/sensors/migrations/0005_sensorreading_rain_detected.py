from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sensors", "0004_gps_optional"),
    ]

    operations = [
        migrations.AddField(
            model_name="sensorreading",
            name="rain_detected",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]

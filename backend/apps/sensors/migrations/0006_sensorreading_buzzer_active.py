from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sensors", "0005_sensorreading_rain_detected"),
    ]

    operations = [
        migrations.AddField(
            model_name="sensorreading",
            name="buzzer_active",
            field=models.BooleanField(blank=True, null=True),
        ),
    ]

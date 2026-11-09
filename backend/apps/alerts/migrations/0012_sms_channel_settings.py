from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0011_chadereka_ward_1_label"),
    ]

    operations = [
        migrations.CreateModel(
            name="SmsChannelSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                (
                    "primary_provider",
                    models.CharField(
                        choices=[("twilio", "Twilio"), ("africastalking", "Africa's Talking")],
                        default="africastalking",
                        max_length=32,
                    ),
                ),
                ("secondary_enabled", models.BooleanField(default=False)),
            ],
            options={"verbose_name": "SMS channel settings"},
        ),
    ]

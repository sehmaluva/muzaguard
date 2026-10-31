from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0007_encrypt_phone_numbers"),
    ]

    operations = [
        migrations.AlterField(
            model_name="alertrecipient",
            name="preferred_language",
            field=models.CharField(
                choices=[("en", "English"), ("sn", "Shona")],
                default="en",
                max_length=8,
            ),
        ),
    ]

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("iks", "0005_frogs_calling_shona_label"),
    ]

    operations = [
        migrations.AddField(
            model_name="iksreport",
            name="whatsapp_message_id",
            field=models.CharField(blank=True, max_length=255, null=True, unique=True),
        ),
    ]

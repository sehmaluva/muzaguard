from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("iks", "0007_free_text_media_and_read_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="iksreport",
            name="ward",
            field=models.CharField(blank=True, default="", max_length=32),
        ),
    ]

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("iks", "0008_iksreport_ward"),
    ]

    operations = [
        migrations.AddField(
            model_name="iksreport",
            name="audio_review",
            field=models.CharField(blank=True, default="", max_length=16),
        ),
        migrations.AddField(
            model_name="iksreport",
            name="submitted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]

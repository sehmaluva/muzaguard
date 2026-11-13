from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0012_sms_channel_settings"),
    ]

    operations = [
        migrations.AddField(
            model_name="alertrecipient",
            name="iks_banned",
            field=models.BooleanField(
                default=False,
                help_text="When set, this number cannot file indigenous flood-sign reports.",
            ),
        ),
        migrations.AlterField(
            model_name="alertrecipient",
            name="community_role",
            field=models.CharField(
                blank=True,
                choices=[
                    ("community_member", "Community member"),
                    ("village_head", "Village head"),
                    ("ward_coordinator", "Ward coordinator"),
                    ("iks_provider", "IKS provider"),
                ],
                default="",
                help_text=(
                    "Trusted flood-sign reporting (village head, ward coordinator, IKS provider) "
                    "is assigned in the directory. Self-registration stores a community member."
                ),
                max_length=32,
            ),
        ),
    ]

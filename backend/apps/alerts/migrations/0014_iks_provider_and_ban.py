from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0013_station_clearance"),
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
                    ("community_member", "Resident"),
                    ("ngo_partner", "NGO partner"),
                    ("village_head", "Village headman"),
                    ("ward_coordinator", "Chief"),
                    ("iks_provider", "IKS provider"),
                ],
                default="",
                help_text=(
                    "Village headman, chief, and IKS provider can file flood signs. "
                    "Residents and NGO partners receive warnings only. "
                    "Self-registration stores a resident."
                ),
                max_length=32,
            ),
        ),
    ]

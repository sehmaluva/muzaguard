"""Profile fields collected during self-registration.

Existing rows were added by an administrator or by the previous one-step
join. They are marked complete so they keep receiving warnings. New
self-registrations stay in progress until the person accepts the privacy
notice.
"""

from django.db import migrations, models


def mark_existing_recipients_complete(apps, schema_editor):
    Recipient = apps.get_model("alerts", "AlertRecipient")
    Recipient.objects.all().update(
        registration_status="complete",
        registration_step="done",
    )


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0008_alter_alertrecipient_preferred_language"),
    ]

    operations = [
        migrations.AddField(
            model_name="alertrecipient",
            name="ward",
            field=models.CharField(
                blank=True,
                choices=[("ward_1", "Ward 1 Chadereka"), ("other", "Other")],
                default="",
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="community_role",
            field=models.CharField(
                blank=True,
                choices=[
                    ("community_member", "Community member"),
                    ("village_head", "Village head"),
                    ("ward_coordinator", "Ward coordinator"),
                ],
                default="",
                help_text=(
                    "What the person said they are. Self-declared only. "
                    "This is not a dashboard login and does not grant any permission."
                ),
                max_length=32,
            ),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="registration_status",
            field=models.CharField(
                choices=[("in_progress", "In progress"), ("complete", "Complete")],
                db_index=True,
                default="in_progress",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="registration_step",
            field=models.CharField(
                blank=True,
                choices=[
                    ("language", "Language"),
                    ("name", "Full name"),
                    ("ward", "Ward"),
                    ("village", "Village"),
                    ("role", "Community role"),
                    ("consent", "Privacy consent"),
                    ("done", "Done"),
                ],
                default="",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="consent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="alertrecipient",
            name="last_inbound_message_id",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.RunPython(mark_existing_recipients_complete, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="alertrecipient",
            name="registration_status",
            field=models.CharField(
                choices=[("in_progress", "In progress"), ("complete", "Complete")],
                db_index=True,
                default="complete",
                max_length=16,
            ),
        ),
    ]

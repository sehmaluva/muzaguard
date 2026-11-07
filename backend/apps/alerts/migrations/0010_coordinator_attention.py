import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("alerts", "0009_recipient_registration"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="alert",
            name="attention_acknowledged_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="alert",
            name="attention_acknowledged_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="acknowledged_alert_attention",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="alert",
            name="attention_escalated_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="alert",
            name="attention_status",
            field=models.CharField(
                blank=True,
                choices=[
                    ("unacknowledged", "Waiting for acknowledgement"),
                    ("acknowledged", "Acknowledged, approval still required"),
                    ("escalated", "Backup notified, approval still required"),
                    ("unrouted", "No duty contact configured"),
                ],
                default="",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="alert",
            name="attention_version",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="alert",
            name="routing_note",
            field=models.TextField(blank=True, default=""),
        ),
        migrations.CreateModel(
            name="DutyContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("ward", models.CharField(choices=[("ward_1", "Ward 1 Chadereka"), ("other", "Other")], max_length=32)),
                ("slot", models.CharField(choices=[("duty", "Duty coordinator"), ("backup", "Backup coordinator")], max_length=16)),
                ("name", models.CharField(max_length=150)),
                ("phone_ciphertext", models.TextField(blank=True, default="")),
                ("phone_hash", models.CharField(blank=True, default="", max_length=64)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["ward", "slot", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="dutycontact",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_active=True),
                fields=("ward", "slot"),
                name="alerts_one_active_duty_slot",
            ),
        ),
        migrations.CreateModel(
            name="StaffNotice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("duty", "Duty"), ("backup", "Backup")], max_length=16)),
                ("version", models.PositiveIntegerField(default=1)),
                ("status", models.CharField(choices=[("accepted", "Provider accepted"), ("failed", "Failed"), ("skipped", "Not sent")], max_length=16)),
                ("recipient_name", models.CharField(blank=True, default="", max_length=150)),
                ("phone_ciphertext", models.TextField(blank=True, default="")),
                ("phone_hash", models.CharField(blank=True, default="", max_length=64)),
                ("provider_message_id", models.CharField(blank=True, default="", max_length=255)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("error_message", models.TextField(blank=True, default="")),
                ("note", models.TextField(blank=True, default="")),
                ("attempts", models.PositiveSmallIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("alert", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="staff_notices", to="alerts.alert")),
            ],
            options={"ordering": ["-created_at", "-pk"]},
        ),
        migrations.AddConstraint(
            model_name="staffnotice",
            constraint=models.UniqueConstraint(
                fields=("alert", "kind", "version"),
                name="alerts_one_staff_notice_per_version",
            ),
        ),
    ]

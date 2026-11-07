from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("alerts", "0009_recipient_registration"),
    ]

    operations = [
        migrations.CreateModel(
            name="MonitoringNode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("device_id", models.CharField(max_length=100, unique=True)),
                ("name", models.CharField(blank=True, default="", max_length=150)),
                ("ward", models.CharField(blank=True, choices=[("ward_1", "Ward 1 Chadereka"), ("other", "Other")], default="", max_length=32)),
                ("village", models.CharField(blank=True, default="", max_length=100)),
                ("is_simulated", models.BooleanField(db_index=True, default=False)),
                ("node_key_hash", models.CharField(blank=True, max_length=64, null=True, unique=True)),
                ("hardware_note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["device_id"],
            },
        ),
    ]

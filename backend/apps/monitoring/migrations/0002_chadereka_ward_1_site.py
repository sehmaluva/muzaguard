"""Fill blank real-station, recipient, and report wards with Chadereka Ward 1.

Conditional and idempotent. Simulated stations, an explicit other ward, and
an unrecognised stored value are not changed. Reverse does nothing, because a
ward that was already Chadereka Ward 1 cannot be separated from one filled here.
"""

from django.db import migrations


def forwards(apps, schema_editor):
    from apps.alerts.site import apply_project_site_backfill

    report = apply_project_site_backfill(
        apps.get_model("monitoring", "MonitoringNode"),
        apps.get_model("alerts", "AlertRecipient"),
        apps.get_model("iks", "IksReport"),
    )
    if report["conflicts"]:
        print("Chadereka Ward 1 backfill left these unrecognised wards unchanged:")
        for item in report["conflicts"]:
            print(f"  {item['record']}: {item['ward']}")


def backwards(apps, schema_editor):
    return


class Migration(migrations.Migration):

    dependencies = [
        ("monitoring", "0001_monitoring_node"),
        ("alerts", "0010_coordinator_attention"),
        ("iks", "0009_report_submitted_at_and_audio_review"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]

"""Timestamps for dissertation latency trials.

Each alert is one trial. Delivery rows repeat the alert timestamps so a
spreadsheet can compute:

* reading received -> assessment created (server time until the dashboard
  decision exists)
* approved_at -> provider accepted_at (coordinator approval until the
  gateway accepts the message)

Run at least 30 trials. Use a new device id per trial, or let the level
return to normal before the next rise, so de-duplication does not collapse
them into one ongoing event.
"""

import csv
from datetime import timezone as datetime_timezone

from django.http import HttpResponse
from django.utils import timezone

from .models import Alert


COLUMNS = (
    "alert_id",
    "device_id",
    "risk_level",
    "forecast_status",
    "alert_status",
    "reading_id",
    "reading_received_at",
    "assessment_id",
    "assessment_created_at",
    "alert_created_at",
    "alert_queued_at",
    "approved_at",
    "approved_by",
    "delivery_id",
    "delivery_created_at",
    "delivery_accepted_at",
    "delivery_sent_at",
    "delivery_status",
    "delivery_channel",
    "seconds_reading_to_assessment",
    "seconds_approval_to_provider_acceptance",
)


def _iso(value):
    if value is None:
        return ""
    if timezone.is_aware(value):
        value = value.astimezone(datetime_timezone.utc)
    return value.isoformat()


def _seconds(start, end):
    if start is None or end is None:
        return ""
    return f"{(end - start).total_seconds():.3f}"


def latency_rows(queryset=None):
    alerts = queryset if queryset is not None else Alert.objects.all()
    alerts = alerts.select_related("approved_by", "reading", "assessment").prefetch_related(
        "deliveries"
    ).order_by("created_at", "pk")
    for alert in alerts:
        deliveries = list(alert.deliveries.all()) or [None]
        approved_by = ""
        if alert.approved_by_id:
            approved_by = alert.approved_by.get_username()
        for delivery in deliveries:
            yield {
                "alert_id": alert.pk,
                "device_id": alert.device_id,
                "risk_level": alert.risk_level,
                "forecast_status": alert.forecast_status,
                "alert_status": alert.status,
                "reading_id": alert.reading_id or "",
                "reading_received_at": _iso(alert.reading_received_at),
                "assessment_id": alert.assessment_id or "",
                "assessment_created_at": _iso(alert.assessment_created_at),
                "alert_created_at": _iso(alert.created_at),
                "alert_queued_at": _iso(alert.queued_at),
                "approved_at": _iso(alert.approved_at),
                "approved_by": approved_by,
                "delivery_id": delivery.pk if delivery else "",
                "delivery_created_at": _iso(delivery.created_at) if delivery else "",
                "delivery_accepted_at": _iso(delivery.accepted_at) if delivery else "",
                "delivery_sent_at": _iso(delivery.sent_at) if delivery else "",
                "delivery_status": delivery.status if delivery else "",
                "delivery_channel": delivery.channel if delivery else "",
                "seconds_reading_to_assessment": _seconds(
                    alert.reading_received_at, alert.assessment_created_at
                ),
                "seconds_approval_to_provider_acceptance": _seconds(
                    alert.approved_at, delivery.accepted_at if delivery else None
                ),
            }


def latency_csv_response(queryset=None, filename="muzaguard-latency-trials.csv"):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.DictWriter(response, fieldnames=COLUMNS)
    writer.writeheader()
    for row in latency_rows(queryset):
        writer.writerow(row)
    return response

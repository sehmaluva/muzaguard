"""Persist a decision snapshot for a reading that has just been stored."""

from .decision import assess_flood_risk
from .models import RiskAssessment


def persist_assessment(device_id: str, assessment, reading=None) -> RiskAssessment:
    received = None
    if reading is not None:
        received = reading.created_at
    elif getattr(assessment, "reading_received_at", None) is not None:
        received = assessment.reading_received_at
    return RiskAssessment.objects.create(
        device_id=device_id,
        reading=reading,
        reading_received_at=received,
        status=assessment.status,
        sensor_risk_level=assessment.sensor_risk_level or "",
        risk_level=assessment.risk_level or "",
        rate_cm_per_min=assessment.rate_cm_per_min,
        window_minutes=assessment.window_minutes,
        elapsed_minutes=assessment.elapsed_minutes,
        confidence=assessment.confidence,
        max_gap_minutes=assessment.max_gap_minutes,
        explanation=assessment.explanation,
        corroboration_status=assessment.corroboration_status,
        corroboration_applied=assessment.corroboration_applied,
        corroboration_reason=assessment.corroboration_reason,
        contributing_report_ids=list(assessment.contributing_report_ids or []),
        based_on_reading_ids=list(assessment.based_on_reading_ids or []),
    )


def record_reading_assessment(reading) -> RiskAssessment:
    """Store the decision for a newly received reading and queue a review alert."""

    assessment = assess_flood_risk(reading.device_id)
    record = persist_assessment(reading.device_id, assessment, reading)
    from apps.alerts.services import queue_pending_alert_for_assessment, station_is_simulated

    if not station_is_simulated(reading.device_id):
        queue_pending_alert_for_assessment(record, require_recipients=False)
    return record

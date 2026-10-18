"""IKS report intake for USSD, WhatsApp, and focal persons."""

from datetime import timedelta

from django.conf import settings
from django.contrib.gis.geos import Point
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import IksReport, Indicator
from .phones import hash_phone
from .registry import INDICATORS


class ReportError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def seed_indicators():
    for item in INDICATORS:
        data = dict(item)
        code = data.pop("code")
        Indicator.objects.update_or_create(code=code, defaults=data)


def default_location():
    lat = float(getattr(settings, "IKS_DEFAULT_LAT", -16.40))
    lng = float(getattr(settings, "IKS_DEFAULT_LNG", 31.05))
    return Point(lng, lat, srid=4326)


def active_indicators():
    return list(Indicator.objects.filter(active=True).order_by("code"))


def find_indicator(token: str):
    cleaned = token.strip().lower().replace(" ", "_")
    indicators = active_indicators()
    for indicator in indicators:
        names = {
            indicator.code,
            indicator.name_en.lower(),
            indicator.name_sn.lower(),
        }
        if cleaned in names or cleaned.replace("_", " ") in names:
            return indicator
    return None


def create_report(
    *,
    indicator,
    source,
    confidence,
    location=None,
    reported_at=None,
    phone="",
    notes="",
    raw_message="",
    recorded_by=None,
):
    if not 1 <= int(confidence) <= 5:
        raise ReportError("Confidence must be a whole number from 1 to 5.")
    return IksReport.objects.create(
        indicator=indicator,
        source=source,
        location=location or default_location(),
        reported_at=reported_at or timezone.now(),
        confidence=int(confidence),
        reporter_phone_hash=hash_phone(phone) if phone else "",
        notes=notes,
        raw_message=raw_message,
        recorded_by=recorded_by,
    )


def corroboration(now=None):
    """Show community reports beside sensor evidence without turning them into an alert."""

    moment = now or timezone.now()
    hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
    since = moment - timedelta(hours=hours)
    reports = list(
        IksReport.objects.filter(reported_at__gte=since).select_related("indicator")
    )
    strong = [report for report in reports if report.confidence >= 4]
    supporting = [report for report in reports if report.confidence >= 3]
    if strong or len(supporting) >= 2:
        priority = "raised"
        reason = (
            "Recent community reports agree strongly enough to raise review priority. "
            "They are shown beside the sensor evidence and do not send an alert by themselves."
        )
    elif reports:
        priority = "noted"
        reason = (
            "A community report is on file. It is not enough on its own to raise review priority."
        )
    else:
        priority = "none"
        reason = "No community reports have arrived in the review window."
    return {
        "priority": priority,
        "report_count": len(reports),
        "strong_report_count": len(strong),
        "window_hours": hours,
        "reason": reason,
        "indicators": sorted({report.indicator.name_en for report in reports}),
    }


def handle_ussd(text: str, phone: str) -> str:
    indicators = active_indicators()
    if not indicators:
        return "END The indicator register is empty."
    parts = [part.strip() for part in (text or "").split("*") if part.strip()]
    if not parts:
        lines = ["CON Muzaguard IKS / Chirevo"]
        for index, indicator in enumerate(indicators, start=1):
            lines.append(f"{index} {indicator.name_en} / {indicator.name_sn}")
        return "\n".join(lines)

    try:
        indicator = indicators[int(parts[0]) - 1]
    except (ValueError, IndexError):
        return "END That choice was not recognised. / Sarudzo haina kuwanikwa."

    if len(parts) == 1:
        return "CON Confidence / Chivimbo (1-5)"
    try:
        confidence = int(parts[1])
    except ValueError:
        return "END Confidence must be from 1 to 5."
    if not 1 <= confidence <= 5:
        return "END Confidence must be from 1 to 5."
    if len(parts) == 2:
        return (
            f"CON Save {indicator.name_en} / {indicator.name_sn} "
            f"at confidence {confidence}?\n1 Yes / Hongu\n2 No / Kwete"
        )
    if parts[2] != "1":
        return "END Report cancelled. / Chirevo chakanzurwa."

    create_report(
        indicator=indicator,
        source=IksReport.SOURCE_USSD,
        confidence=confidence,
        phone=phone,
        raw_message=text or "",
    )
    return (
        f"END Report saved: {indicator.name_sn}. "
        f"Chirevo chachengetwa. It will be shown to the reviewer."
    )


def parse_whatsapp_text(text: str):
    tokens = (text or "").strip().split()
    if len(tokens) < 2:
        raise ReportError(
            "Send: indicator confidence, for example river_muddy 4. "
            "Tumirai: chiratidzo chivimbo, semuenzaniso river_muddy 4."
        )
    indicator = find_indicator(tokens[0])
    if indicator is None and len(tokens) >= 3:
        indicator = find_indicator(" ".join(tokens[:-1]))
        confidence_token = tokens[-1]
        coord_tokens = []
    else:
        confidence_token = tokens[1]
        coord_tokens = tokens[2:]
    if indicator is None:
        raise ReportError(
            "Indicator was not recognised. Send the code from the register, such as river_muddy."
        )
    try:
        confidence = int(confidence_token)
    except ValueError as exc:
        raise ReportError("Confidence must be a whole number from 1 to 5.") from exc
    location = None
    if len(coord_tokens) >= 2:
        try:
            lat = float(coord_tokens[0])
            lng = float(coord_tokens[1])
        except ValueError as exc:
            raise ReportError("Location must be latitude then longitude.") from exc
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ReportError("Location is outside the valid latitude and longitude range.")
        location = Point(lng, lat, srid=4326)
    return indicator, confidence, location


def confirmation(indicator, confidence):
    return (
        f"Chirevo chachengetwa: {indicator.name_sn}, chivimbo {confidence}. "
        f"Report saved: {indicator.name_en}, confidence {confidence}. "
        "A reviewer will see it beside the sensor readings."
    )


def ingest_whatsapp_message(*, phone: str, text: str, reported_at=None):
    indicator, confidence, location = parse_whatsapp_text(text)
    when = reported_at
    if isinstance(when, str):
        when = parse_datetime(when)
    report = create_report(
        indicator=indicator,
        source=IksReport.SOURCE_WHATSAPP,
        confidence=confidence,
        location=location,
        reported_at=when,
        phone=phone,
        raw_message=text,
    )
    return report, confirmation(indicator, confidence)


def whatsapp_messages_from_payload(payload):
    """Accept a sandbox body or a Meta WhatsApp Cloud API webhook."""

    if not isinstance(payload, dict):
        return []
    messages = []
    if payload.get("text") or payload.get("indicator_code"):
        messages.append(
            {
                "phone": str(payload.get("from") or payload.get("phone") or ""),
                "text": payload.get("text")
                or f"{payload.get('indicator_code', '')} {payload.get('confidence', '')}".strip(),
                "reported_at": payload.get("reported_at"),
            }
        )
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for message in value.get("messages") or []:
                text = ((message.get("text") or {}).get("body")) or ""
                messages.append(
                    {
                        "phone": str(message.get("from") or ""),
                        "text": text,
                        "reported_at": None,
                    }
                )
    return messages

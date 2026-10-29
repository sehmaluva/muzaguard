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
    media_type="none",
    media_url="",
    media_caption="",
    media_mime_type="",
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
        media_type=media_type,
        media_url=media_url,
        media_caption=media_caption,
        media_mime_type=media_mime_type,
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
    """Multi-level USSD interface for recipient registration, status check, and IKS reporting."""
    from apps.alerts.models import AlertRecipient
    from apps.alerts.phones import normalize_phone
    from apps.alerts.services import deactivate_recipient, register_or_update_recipient

    indicators = active_indicators()
    parts = [part.strip() for part in (text or "").split("*") if part.strip()]

    # Level 0: Main Menu
    if not parts:
        return (
            "CON Muzaguard Flood Warning / Yambiro yeMafashamo\n"
            "1 Nyoresa yambiro (Register for SMS alerts)\n"
            "2 Chirevo chemvura (Report flood sign / IKS)\n"
            "3 Tarisa mamiriro (Check status / Unsubscribe)"
        )

    first = parts[0]

    # Check for direct indicator token (e.g. river_muddy or ants_moving) for shortcut reporting
    direct_indicator = find_indicator(first)
    if direct_indicator:
        if len(parts) == 1:
            return "CON Confidence / Chivimbo (1-5)"
        try:
            confidence = int(parts[1])
            if not 1 <= confidence <= 5:
                return "END Confidence must be from 1 to 5."
        except ValueError:
            return "END Confidence must be from 1 to 5."
        if len(parts) == 2:
            return (
                f"CON Save {direct_indicator.name_en} / {direct_indicator.name_sn} "
                f"at confidence {confidence}?\n1 Yes / Hongu\n2 No / Kwete"
            )
        if parts[2] != "1":
            return "END Report cancelled. / Chirevo chakanzurwa."
        create_report(
            indicator=direct_indicator,
            source=IksReport.SOURCE_USSD,
            confidence=confidence,
            phone=phone,
            raw_message=text or "",
        )
        return (
            f"END Report saved: {direct_indicator.name_sn}. "
            f"Chirevo chachengetwa. It will be shown to the reviewer."
        )

    # 1: User Registration
    if first == "1":
        norm_phone = normalize_phone(phone)
        existing = AlertRecipient.objects.filter(phone_number=norm_phone, is_active=True).first()

        if existing:
            if len(parts) == 1:
                return (
                    "CON Munonyoreswa kare muChadereka Ward 1.\n"
                    "1 Gadzirisa mutauro (Update language)\n"
                    "2 Dzima kunyoresa (Unsubscribe)"
                )
            if parts[1] == "2":
                deactivate_recipient(phone)
                return "END Nhamba yenyu yadzimwa kubva muyambiro dze mafashamo. / Unsubscribed from alerts."
            if parts[1] == "1":
                if len(parts) == 2:
                    return (
                        "CON Sarudza mutauro / Choose language:\n"
                        "1 Shona\n"
                        "2 English\n"
                        "3 Zvose / Both"
                    )
                lang_choice = parts[2]
                lang_map = {"1": AlertRecipient.LANG_SHONA, "2": AlertRecipient.LANG_ENGLISH, "3": AlertRecipient.LANG_BOTH}
                selected_lang = lang_map.get(lang_choice, AlertRecipient.LANG_BOTH)
                register_or_update_recipient(
                    phone=phone,
                    source=AlertRecipient.REG_USSD,
                    language=selected_lang,
                    channel=AlertRecipient.CHANNEL_SMS,
                )
                return "END Mutauro wagadziriswa. / Language preference updated successfully."
            return "END Sarudzo haina kuwanikwa. / Choice not recognized."

        # New registration
        if len(parts) == 1:
            return (
                "CON Sarudza mutauro / Choose language:\n"
                "1 Shona\n"
                "2 English\n"
                "3 Zvose / Both"
            )
        lang_choice = parts[1]
        lang_map = {"1": AlertRecipient.LANG_SHONA, "2": AlertRecipient.LANG_ENGLISH, "3": AlertRecipient.LANG_BOTH}
        selected_lang = lang_map.get(lang_choice, AlertRecipient.LANG_BOTH)
        register_or_update_recipient(
            phone=phone,
            source=AlertRecipient.REG_USSD,
            language=selected_lang,
            channel=AlertRecipient.CHANNEL_SMS,
        )
        return (
            "END Waita basa! Nhamba yenyu yanyoreswa kugamuchira yambiro dze mafashamo muChadereka Ward 1.\n"
            "Thank you! Your phone number is registered for flood warnings in Chadereka Ward 1."
        )

    # 2: IKS Indicator Reporting
    if first == "2":
        if not indicators:
            return "END The indicator register is empty."
        if len(parts) == 1:
            lines = ["CON Muzaguard IKS / Chirevo"]
            for index, indicator in enumerate(indicators, start=1):
                lines.append(f"{index} {indicator.name_en} / {indicator.name_sn}")
            return "\n".join(lines)

        try:
            indicator = indicators[int(parts[1]) - 1]
        except (ValueError, IndexError):
            return "END That choice was not recognised. / Sarudzo haina kuwanikwa."

        if len(parts) == 2:
            return "CON Confidence / Chivimbo (1-5)"
        try:
            confidence = int(parts[2])
            if not 1 <= confidence <= 5:
                return "END Confidence must be from 1 to 5."
        except ValueError:
            return "END Confidence must be from 1 to 5."

        if len(parts) == 3:
            return (
                f"CON Save {indicator.name_en} / {indicator.name_sn} "
                f"at confidence {confidence}?\n1 Yes / Hongu\n2 No / Kwete"
            )
        if parts[3] != "1":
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

    # 3: Check Status / Unsubscribe
    if first == "3":
        norm_phone = normalize_phone(phone)
        existing = AlertRecipient.objects.filter(phone_number=norm_phone, is_active=True).first()
        if existing:
            lang_label = existing.get_preferred_language_display()
            return (
                f"END Nhamba yenyu ({existing.phone_number}) yakanyoreswa muChadereka Ward 1. "
                f"Mutauro: {lang_label}.\n"
                "Registered for flood alerts. Dial *384# and select 1 to unsubscribe."
            )
        return (
            "END Nhamba yenyu haina kunyoreswa. Shandisai sarudzo 1 kunyoresa.\n"
            "You are not registered. Dial *384# and select 1 to register."
        )

    return "END That choice was not recognised. / Sarudzo haina kuwanikwa."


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


def ingest_whatsapp_message(
    *,
    phone: str,
    text: str,
    reported_at=None,
    media_type="none",
    media_url="",
    media_caption="",
    media_mime_type="",
    location=None,
):
    parsed_indicator = None
    parsed_confidence = 3
    parsed_location = location

    clean_text = (text or "").strip()
    if clean_text:
        try:
            parsed_indicator, parsed_confidence, loc = parse_whatsapp_text(clean_text)
            if loc:
                parsed_location = loc
        except ReportError:
            if media_type != "none":
                indicators = active_indicators()
                parsed_indicator = indicators.first() if hasattr(indicators, "first") else (indicators[0] if indicators else None)
            else:
                raise
    elif media_type != "none":
        indicators = active_indicators()
        parsed_indicator = indicators.first() if hasattr(indicators, "first") else (indicators[0] if indicators else None)
        if not parsed_indicator:
            raise ReportError("No active indicators in the register.")
    else:
        raise ReportError("Please provide an indicator code and confidence, or attach media.")

    if not parsed_indicator:
        raise ReportError("Could not identify flood indicator.")

    when = reported_at
    if isinstance(when, str):
        when = parse_datetime(when)

    report = create_report(
        indicator=parsed_indicator,
        source=IksReport.SOURCE_WHATSAPP,
        confidence=parsed_confidence,
        location=parsed_location,
        reported_at=when,
        phone=phone,
        raw_message=clean_text or media_caption or f"[{media_type}]",
        media_type=media_type,
        media_url=media_url,
        media_caption=media_caption or clean_text,
        media_mime_type=media_mime_type,
    )
    return report, confirmation(parsed_indicator, parsed_confidence)


def whatsapp_messages_from_payload(payload):
    """Accept a sandbox body or a Meta WhatsApp Cloud API webhook."""

    if not isinstance(payload, dict):
        return []
    messages = []
    if payload.get("text") or payload.get("indicator_code") or payload.get("media_type"):
        text = payload.get("text") or f"{payload.get('indicator_code', '')} {payload.get('confidence', '')}".strip()
        loc = None
        if payload.get("location") and isinstance(payload.get("location"), dict):
            loc = Point(float(payload["location"]["lng"]), float(payload["location"]["lat"]), srid=4326)
        messages.append(
            {
                "phone": str(payload.get("from") or payload.get("phone") or ""),
                "text": text,
                "reported_at": payload.get("reported_at"),
                "media_type": payload.get("media_type", "none"),
                "media_url": payload.get("media_url", ""),
                "media_caption": payload.get("media_caption", ""),
                "media_mime_type": payload.get("media_mime_type", ""),
                "location": loc,
            }
        )
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for message in value.get("messages") or []:
                msg_type = message.get("type", "text")
                phone = str(message.get("from") or "")
                text = ""
                media_type = "none"
                media_url = ""
                media_caption = ""
                media_mime_type = ""
                loc = None

                if msg_type == "text":
                    text = ((message.get("text") or {}).get("body")) or ""
                elif msg_type == "image":
                    img = message.get("image") or {}
                    media_type = "image"
                    media_caption = img.get("caption") or ""
                    text = media_caption
                    media_mime_type = img.get("mime_type") or "image/jpeg"
                    media_url = img.get("id") or img.get("link") or ""
                elif msg_type in ("audio", "voice"):
                    aud = message.get("audio") or message.get("voice") or {}
                    media_type = "audio"
                    media_mime_type = aud.get("mime_type") or "audio/ogg"
                    media_url = aud.get("id") or aud.get("link") or ""
                elif msg_type == "location":
                    location_obj = message.get("location") or {}
                    if "latitude" in location_obj and "longitude" in location_obj:
                        loc = Point(float(location_obj["longitude"]), float(location_obj["latitude"]), srid=4326)
                    text = location_obj.get("name") or "Shared location"

                messages.append(
                    {
                        "phone": phone,
                        "text": text,
                        "reported_at": None,
                        "media_type": media_type,
                        "media_url": media_url,
                        "media_caption": media_caption,
                        "media_mime_type": media_mime_type,
                        "location": loc,
                    }
                )
    return messages

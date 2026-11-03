"""IKS report intake for USSD, WhatsApp, and focal persons."""

import hashlib
import hmac
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.gis.geos import Point
from django.db import IntegrityError
from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

from .models import IksReport, Indicator
from .registry import INDICATORS


class ReportError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class DuplicateWhatsAppMessage(Exception):
    """A Meta webhook retry for a wamid that already created a report."""

    def __init__(self, report):
        super().__init__("duplicate whatsapp message")
        self.report = report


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
    try:
        return list(Indicator.objects.filter(active=True).order_by("code"))
    except Exception:
        class FallbackIndicator:
            def __init__(self, d):
                self.code = d["code"]
                self.name_en = d.get("name_en", "")
                self.name_sn = d.get("name_sn", "")
                self.category = d.get("category", "")
                self.meaning_en = d.get("meaning_en", "")
                self.meaning_sn = d.get("meaning_sn", "")
                self.season = d.get("season", "")
        return [FallbackIndicator(d) for d in INDICATORS]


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
    whatsapp_message_id=None,
):
    if not 1 <= int(confidence) <= 5:
        raise ReportError("Confidence must be a whole number from 1 to 5.")
    if not isinstance(indicator, Indicator):
        code = getattr(indicator, "code", str(indicator))
        try:
            indicator, _ = Indicator.objects.get_or_create(
                code=code,
                defaults={
                    "name_en": getattr(indicator, "name_en", code),
                    "name_sn": getattr(indicator, "name_sn", code),
                    "category": getattr(indicator, "category", "weather"),
                },
            )
        except Exception:
            return None
    try:
        report = IksReport(
            indicator=indicator,
            source=source,
            location=location or default_location(),
            reported_at=reported_at or timezone.now(),
            confidence=int(confidence),
            media_type=media_type,
            media_url=media_url,
            media_caption=media_caption,
            media_mime_type=media_mime_type,
            notes=notes,
            raw_message=raw_message,
            recorded_by=recorded_by,
            whatsapp_message_id=whatsapp_message_id or None,
        )
        if phone:
            from apps.core.phone_crypto import InvalidPhone

            try:
                report.set_reporter_phone(phone)
            except InvalidPhone:
                pass
        report.save()
        return report
    except IntegrityError:
        raise
    except Exception:
        return None


def corroboration(now=None):
    """Summarise resident reports in the corroboration window.

    ``priority`` is ``raised`` when enough reports meet the confidence bar.
    That flag does not send an alert. The rate-of-rise decision raises the
    sensor level by one step only when this priority is ``raised`` and the
    river is actually rising.
    """

    moment = now or timezone.now()
    hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
    min_reports = int(getattr(settings, "IKS_CORROBORATION_MIN_REPORTS", 2))
    min_confidence = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
    since = moment - timedelta(hours=hours)
    reports = list(
        IksReport.objects.filter(reported_at__gte=since).select_related("indicator")
    )
    qualifying = [report for report in reports if report.confidence >= min_confidence]
    strong = [report for report in reports if report.confidence >= 4]
    if len(qualifying) >= max(min_reports, 1):
        priority = "raised"
        reason = (
            f"{len(qualifying)} community report(s) in the last {hours:g} h "
            f"meet the minimum of {min_reports} at confidence {min_confidence} or higher. "
            "If the sensor trend is rising they can raise the level by one step. "
            "Reports alone do not create an alert."
        )
    elif reports:
        priority = "noted"
        reason = (
            f"{len(reports)} community report(s) are in the last {hours:g} h, "
            f"which is below the minimum of {min_reports} at confidence {min_confidence} or higher. "
            "They are noted and do not raise the level."
        )
    else:
        priority = "none"
        reason = "No community reports have arrived in the corroboration window."
    return {
        "priority": priority,
        "report_count": len(reports),
        "qualifying_report_count": len(qualifying),
        "strong_report_count": len(strong),
        "window_hours": hours,
        "min_reports": min_reports,
        "min_confidence": min_confidence,
        "reason": reason,
        "indicators": sorted({report.indicator.name_en for report in reports}),
        "report_ids": [report.pk for report in reports],
        "qualifying_report_ids": [report.pk for report in qualifying],
    }


def handle_ussd(text: str, phone: str, service_code: str = "") -> str:
    """Multi-level USSD interface for recipient registration, status check, and IKS reporting."""
    from apps.alerts.models import AlertRecipient
    from apps.alerts.phones import normalize_phone
    from apps.alerts.services import deactivate_recipient, register_or_update_recipient

    raw_text = (text or "").strip().rstrip("#")
    parts = [part.strip() for part in raw_text.split("*") if part.strip()]

    # Strip any leading service code or subchannel prefix dynamically
    active_code = str(service_code or getattr(settings, "USSD_SERVICE_CODE", "")).strip().strip("*#")
    code_parts = [p.strip() for p in active_code.split("*") if p.strip()]
    if code_parts and len(parts) >= len(code_parts) and parts[:len(code_parts)] == code_parts:
        parts = parts[len(code_parts):]
    elif parts and parts[0] == "384":
        parts = parts[1:]
        # Any subchannel after 384 (e.g. 5 digits or whatever channel Africa's Talking assigns)
        if parts and parts[0].isdigit() and len(parts[0]) >= 3:
            parts = parts[1:]
    elif parts and parts[0].isdigit() and len(parts[0]) >= 3 and parts[0] not in ("1", "2"):
        parts = parts[1:]

    # Level 0: Language selection (Strict language separation: English or Shona up to the end)
    if not parts:
        return (
            "CON Muzaguard Early Warning / Yambiro\n"
            "1 English\n"
            "2 ChiShona"
        )

    indicators = active_indicators()
    norm_phone = normalize_phone(phone)
    existing = None
    try:
        existing = AlertRecipient.objects.filter(phone_number=norm_phone, is_active=True).first()
    except Exception:
        existing = None

    first = parts[0]

    # Direct indicator token shortcut (e.g. river_muddy or ants_moving)
    direct_indicator = find_indicator(first)
    if direct_indicator:
        is_shona = existing and existing.preferred_language == AlertRecipient.LANG_SHONA
        if len(parts) == 1:
            return "CON Chivimbo chenyu (1-5):" if is_shona else "CON Confidence level (1-5):"
        try:
            confidence = int(parts[1])
            if not 1 <= confidence <= 5:
                return "END Chivimbo chinofanira kuva pakati pe 1 ne 5." if is_shona else "END Confidence must be between 1 and 5."
        except ValueError:
            return "END Chivimbo chinofanira kuva pakati pe 1 ne 5." if is_shona else "END Confidence must be between 1 and 5."

        create_report(
            indicator=direct_indicator,
            source=IksReport.SOURCE_USSD,
            confidence=confidence,
            phone=phone,
            raw_message=text or "",
        )
        if is_shona:
            return f"END Chirevo chachengetwa: {direct_indicator.name_sn}. Maita basa nekupa ruzivo."
        return f"END Report saved: {direct_indicator.name_en}. Thank you for reporting."

    # 1: ENGLISH FLOW (100% English from start to end)
    if first == "1":
        if len(parts) == 1:
            return (
                "CON Muzaguard Flood Warning (English)\n"
                "1 Register for flood SMS alerts\n"
                "2 Report flood sign (IKS)\n"
                "3 Check status / Unsubscribe"
            )

        action = parts[1]

        # 1*1: Register (English)
        if action == "1":
            register_or_update_recipient(
                phone=phone,
                source=AlertRecipient.REG_USSD,
                language=AlertRecipient.LANG_ENGLISH,
                channel=AlertRecipient.CHANNEL_SMS,
            )
            return "END Thank you! Your phone number is registered for flood warning SMS in English for Chadereka Ward 1."

        # 1*2: Report Flood Sign (English)
        if action == "2":
            if not indicators:
                return "END The indicator register is empty."
            if len(parts) == 2:
                lines = ["CON Muzaguard Flood Signs (English)"]
                for idx, ind in enumerate(indicators, start=1):
                    lines.append(f"{idx} {ind.name_en}")
                return "\n".join(lines)

            try:
                indicator = indicators[int(parts[2]) - 1]
            except (ValueError, IndexError):
                return "END Invalid choice. Please try again."

            if len(parts) == 3:
                return f"CON {indicator.name_en}\nRate confidence level (1-5):"

            try:
                confidence = int(parts[3])
                if not 1 <= confidence <= 5:
                    return "END Confidence must be between 1 and 5."
            except ValueError:
                return "END Confidence must be between 1 and 5."

            create_report(
                indicator=indicator,
                source=IksReport.SOURCE_USSD,
                confidence=confidence,
                phone=phone,
                raw_message=text or "",
            )
            return f"END Report saved: {indicator.name_en}. Thank you for reporting."

        # 1*3: Check Status / Unsubscribe (English)
        if action == "3":
            if existing:
                if len(parts) == 2:
                    return (
                        f"CON Status: Registered in English for Chadereka Ward 1.\n"
                        "1 Unsubscribe\n"
                        "2 Switch language to Shona"
                    )
                if parts[2] == "1":
                    deactivate_recipient(phone)
                    return "END You have successfully unsubscribed from Muzaguard alerts."
                if parts[2] == "2":
                    register_or_update_recipient(phone=phone, language=AlertRecipient.LANG_SHONA)
                    return "END Language preference updated to Shona. Maita basa."
                return "END Choice not recognized."
            ussd_code = getattr(settings, "USSD_SERVICE_CODE", "*384#")
            return f"END Your number is not registered. Dial {ussd_code} and select 1, then 1 to register."

        return "END Choice not recognized. Please try again."

    # 2: CHISHONA FLOW (100% ChiShona from start to end)
    if first == "2":
        if len(parts) == 1:
            return (
                "CON Yambiro yeMafashamo (ChiShona)\n"
                "1 Nyoresa yambiro dzeSMS\n"
                "2 Chirevo chechiratidzo chemvura (IKS)\n"
                "3 Mamiriro / Dzima kunyoresa"
            )

        action = parts[1]

        # 2*1: Nyoresa Yambiro (Shona)
        if action == "1":
            register_or_update_recipient(
                phone=phone,
                source=AlertRecipient.REG_USSD,
                language=AlertRecipient.LANG_SHONA,
                channel=AlertRecipient.CHANNEL_SMS,
            )
            return "END Maita basa! Nhamba yenyu yanyoreswa kugamuchira yambiro dze mafashamo muChiShona muChadereka Ward 1."

        # 2*2: Chirevo chechiratidzo chemvura / IKS (Shona)
        if action == "2":
            if not indicators:
                return "END Hapasati pava nezviratidzo zvakanyorwa."
            if len(parts) == 2:
                lines = ["CON Zviratidzo zveMvura (ChiShona)"]
                for idx, ind in enumerate(indicators, start=1):
                    lines.append(f"{idx} {ind.name_sn}")
                return "\n".join(lines)

            try:
                indicator = indicators[int(parts[2]) - 1]
            except (ValueError, IndexError):
                return "END Sarudzo haina kuwanikwa. Edzai zvakare."

            if len(parts) == 3:
                return f"CON {indicator.name_sn}\nChivimbo chenyu (1-5):"

            try:
                confidence = int(parts[3])
                if not 1 <= confidence <= 5:
                    return "END Chivimbo chinofanira kuva pakati pe 1 ne 5."
            except ValueError:
                return "END Chivimbo chinofanira kuva pakati pe 1 ne 5."

            create_report(
                indicator=indicator,
                source=IksReport.SOURCE_USSD,
                confidence=confidence,
                phone=phone,
                raw_message=text or "",
            )
            return f"END Chirevo chachengetwa: {indicator.name_sn}. Maita basa nekupa ruzivo."

        # 2*3: Mamiriro / Dzima kunyoresa (Shona)
        if action == "3":
            if existing:
                if len(parts) == 2:
                    return (
                        "CON Mamiriro: Makanyoreswa muChiShona muChadereka Ward 1.\n"
                        "1 Dzima kunyoresa\n"
                        "2 Shandura kuenda kuEnglish"
                    )
                if parts[2] == "1":
                    deactivate_recipient(phone)
                    return "END Nhamba yenyu yadzimwa kubva muyambiro dzemafashamo."
                if parts[2] == "2":
                    register_or_update_recipient(phone=phone, language=AlertRecipient.LANG_ENGLISH)
                    return "END Mutauro wenyu wachinjwa kuEnglish. Thank you."
                return "END Sarudzo haina kuwanikwa."
            ussd_code = getattr(settings, "USSD_SERVICE_CODE", "*384#")
            return f"END Nhamba yenyu haina kunyoreswa. Shandisai {ussd_code} vosarudza 2, vozoisa 1 kunyoresa."

        return "END Sarudzo haina kuwanikwa. Edzai zvakare."

    return "END Choice not recognized / Sarudzo haina kuwanikwa."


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


def whatsapp_help_message():
    """Bilingual reply when a message is not an indicator code plus confidence."""

    codes = [indicator.code for indicator in active_indicators()[:4]]
    listed = ", ".join(codes) if codes else "river_muddy"
    return (
        "Muzaguard: Send an indicator code and a confidence from 1 to 5, "
        "for example river_muddy 4. "
        "Tumirai chiratidzo nechivimbo kubva pa 1 kusvika pa 5, semuenzaniso river_muddy 4. "
        f"Codes / zviratidzo: {listed}."
    )


def sign_whatsapp_body(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return "sha256=" + digest


def whatsapp_signature_is_valid(raw_body: bytes, header: str | None) -> bool:
    """Check Meta's X-Hub-Signature-256 header.

    DEBUG with no WHATSAPP_APP_SECRET accepts the post and logs a warning.
    Any other missing secret fails closed. A missing or wrong signature is
    rejected with a constant-time compare.
    """

    secret = (getattr(settings, "WHATSAPP_APP_SECRET", "") or "").strip()
    if not secret:
        if getattr(settings, "DEBUG", False):
            logger.warning(
                "WHATSAPP_APP_SECRET is unset; accepting the WhatsApp webhook because DEBUG is true."
            )
            return True
        logger.error("WHATSAPP_APP_SECRET is unset; rejecting the WhatsApp webhook.")
        return False
    provided = (header or "").strip().lower()
    expected = sign_whatsapp_body(raw_body or b"", secret)
    if hmac.compare_digest(provided, expected):
        return True
    logger.warning("WhatsApp webhook rejected: signature missing or invalid.")
    return False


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
    message_id="",
):
    """Save a text report of ``indicator confidence``.

    Media with no code, a shared pin with no code, and text that does not
    parse are refused. Nothing is defaulted to the first indicator.
    """

    wamid = (message_id or "").strip()
    if wamid:
        existing = IksReport.objects.filter(whatsapp_message_id=wamid).first()
        if existing is not None:
            raise DuplicateWhatsAppMessage(existing)

    clean_text = (text or "").strip()
    parsed_location = location
    if not clean_text:
        raise ReportError(whatsapp_help_message())
    try:
        parsed_indicator, parsed_confidence, loc = parse_whatsapp_text(clean_text)
        if not 1 <= int(parsed_confidence) <= 5:
            raise ReportError(whatsapp_help_message())
    except ReportError:
        raise ReportError(whatsapp_help_message()) from None
    if loc is not None:
        parsed_location = loc

    when = reported_at
    if isinstance(when, str):
        when = parse_datetime(when)

    try:
        report = create_report(
            indicator=parsed_indicator,
            source=IksReport.SOURCE_WHATSAPP,
            confidence=parsed_confidence,
            location=parsed_location,
            reported_at=when,
            phone=phone,
            raw_message=clean_text,
            media_type=media_type,
            media_url=media_url,
            media_caption=media_caption or clean_text,
            media_mime_type=media_mime_type,
            whatsapp_message_id=wamid or None,
        )
    except IntegrityError:
        existing = IksReport.objects.filter(whatsapp_message_id=wamid).first() if wamid else None
        if existing is not None:
            raise DuplicateWhatsAppMessage(existing)
        raise
    if report is None:
        raise ReportError(
            "Muzaguard could not save that report. Please send it again. "
            "Hatina kukwanisa kuchengeta chirevo. Tumirai zvakare."
        )
    return report, confirmation(parsed_indicator, parsed_confidence)


def _inbound_whatsapp_phone(raw) -> str:
    """Map Meta ``from`` / ``wa_id`` onto the E.164 form stored for recipients.

    The webhook value is digits with no leading plus. ``normalize_phone``
    also drops a trunk 0 written after 263 so the HMAC matches a number
    added on the web as ``077…`` or ``+263…``.
    """

    from apps.alerts.phones import normalize_phone

    raw_phone = str(raw or "").strip()
    return normalize_phone(raw_phone) or raw_phone


def _debug_sandbox_message(payload):
    """Local-only body ``{text, phone}``. Production webhooks ignore it."""

    text = payload.get("text") or f"{payload.get('indicator_code', '')} {payload.get('confidence', '')}".strip()
    loc = None
    location = payload.get("location")
    if isinstance(location, dict) and "lng" in location and "lat" in location:
        loc = Point(float(location["lng"]), float(location["lat"]), srid=4326)
    return {
        "phone": _inbound_whatsapp_phone(payload.get("from") or payload.get("phone") or ""),
        "text": text,
        "reported_at": payload.get("reported_at"),
        "media_type": payload.get("media_type", "none"),
        "media_url": payload.get("media_url", ""),
        "media_caption": payload.get("media_caption", ""),
        "media_mime_type": payload.get("media_mime_type", ""),
        "location": loc,
        "message_id": str(payload.get("id") or payload.get("message_id") or ""),
    }


def whatsapp_messages_from_payload(payload):
    """Read messages from a Meta WhatsApp Cloud API webhook.

    A top-level ``text`` / ``indicator_code`` / ``media_type`` body is
    accepted only when DEBUG is true, for local testing. Production posts
    must use the Meta ``entry`` envelope.
    """

    if not isinstance(payload, dict):
        return []
    messages = []
    sandbox = payload.get("text") or payload.get("indicator_code") or payload.get("media_type")
    if settings.DEBUG and not payload.get("entry") and sandbox:
        return [_debug_sandbox_message(payload)]
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for message in value.get("messages") or []:
                msg_type = message.get("type", "text")
                phone = _inbound_whatsapp_phone(message.get("from") or "")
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
                    # A pin is not an indicator code. Coordinates typed after the
                    # code stay on text messages, which parse_whatsapp_text reads.
                    location_obj = message.get("location") or {}
                    if "latitude" in location_obj and "longitude" in location_obj:
                        loc = Point(float(location_obj["longitude"]), float(location_obj["latitude"]), srid=4326)
                    text = ""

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
                        "message_id": str(message.get("id") or ""),
                    }
                )
    return messages


def _meta_status_error(error) -> str:
    """Keep Meta's title and the longer reason, then let the sanitizer mask phones."""

    if not isinstance(error, dict):
        return "Meta WhatsApp delivery failed"
    parts = []
    candidates = [error.get("title"), error.get("message")]
    error_data = error.get("error_data")
    if isinstance(error_data, dict):
        candidates.append(error_data.get("details"))
    for value in candidates:
        text = str(value or "").strip()
        if text and text not in parts:
            parts.append(text)
    if parts:
        return ": ".join(parts)
    code = error.get("code")
    if code:
        return f"Error {code}"
    return "Meta WhatsApp delivery failed"


def handle_whatsapp_statuses(payload: dict) -> int:
    """Process outbound delivery status updates from Meta WhatsApp Cloud API webhooks.

    Reconciles asynchronous drops (e.g., recipient not in test whitelist or 24h window closed)
    by updating AlertDelivery status and recording the sanitized Meta reason.
    """
    from apps.alerts.models import AlertDelivery
    from apps.alerts.sanitizer import sanitize_error

    if not isinstance(payload, dict):
        return 0

    updated = 0
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for item in value.get("statuses") or []:
                wamid = item.get("id")
                st = item.get("status")
                if not wamid:
                    continue

                deliveries = AlertDelivery.objects.filter(sandbox_message_id=wamid)
                if not deliveries.exists():
                    continue

                if st == "failed":
                    errors = item.get("errors") or []
                    err_msgs = [_meta_status_error(e) for e in errors]
                    full_err = sanitize_error("; ".join(err_msgs) or "Meta WhatsApp delivery failed")
                    for d in deliveries:
                        if d.status != AlertDelivery.STATUS_FAILED:
                            d.status = AlertDelivery.STATUS_FAILED
                            d.error_message = full_err
                            d.save(update_fields=["status", "error_message"])
                            alert = d.alert
                            alert.failed_count = alert.deliveries.filter(status=AlertDelivery.STATUS_FAILED).count()
                            alert.succeeded_count = alert.deliveries.filter(status=AlertDelivery.STATUS_SENT).count()
                            alert.save(update_fields=["failed_count", "succeeded_count"])
                            updated += 1
    return updated

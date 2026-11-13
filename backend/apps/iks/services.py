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

from .keywords import (
    DEFAULT_FREE_TEXT_CONFIDENCE,
    extract_confidence,
    match_indicator_codes,
)
from .models import IksMedia, IksReport, Indicator
from .registry import INDICATORS, LEGACY_CODES
from .whatsapp_media import WhatsAppMediaError, download_whatsapp_media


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
    # Retain protected old report links, but never offer dummy signs again.
    Indicator.objects.filter(code__in=LEGACY_CODES).update(active=False)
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
            indicator.code.lower(),
            indicator.name_en.lower(),
            indicator.name_sn.lower(),
        }
        if cleaned in names or cleaned.replace("_", " ") in names:
            return indicator
    return None


def _as_indicator(value):
    """Return a stored Indicator, or None when the value cannot be resolved."""

    if value is None:
        return None
    if isinstance(value, Indicator):
        return value
    code = getattr(value, "code", str(value))
    try:
        indicator, _created = Indicator.objects.get_or_create(
            code=code,
            defaults={
                "name_en": getattr(value, "name_en", code),
                "name_sn": getattr(value, "name_sn", code),
                "category": getattr(value, "category", "weather"),
            },
        )
    except Exception:
        return None
    return indicator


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
    matched_indicators=None,
    submitted_at=None,
    language="",
):
    if not 1 <= int(confidence) <= 5:
        raise ReportError("Confidence must be a whole number from 1 to 5.")
    resolved = []
    for item in matched_indicators or []:
        stored = _as_indicator(item)
        if stored is not None and all(existing.pk != stored.pk for existing in resolved):
            resolved.append(stored)
    primary = _as_indicator(indicator)
    if primary is None and resolved:
        primary = resolved[0]
    if primary is not None and all(existing.pk != primary.pk for existing in resolved):
        resolved.insert(0, primary)
    # A caller that passed an indicator-like object which could not be stored
    # should fail the same way as before, instead of saving an unclassified row.
    if indicator is not None and primary is None and media_type != "audio":
        return None
    audio_review = ""
    if media_type == "audio":
        primary = None
        resolved = []
        audio_review = "awaiting"
    try:
        report = IksReport(
            indicator=primary,
            audio_review=audio_review,
            submitted_at=submitted_at,
            source=source,
            language=language,
            group=primary.category if primary else "",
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
        if report.reporter_phone_hash:
            from apps.alerts.models import AlertRecipient

            recipient = (
                AlertRecipient.objects.filter(phone_hash=report.reporter_phone_hash)
                .only("ward", "registration_status", "preferred_language")
                .first()
            )
            if (
                recipient is not None
                and recipient.registration_status == AlertRecipient.STATUS_COMPLETE
                and recipient.ward
            ):
                report.ward = recipient.ward
        if not report.language and report.reporter_phone_hash and recipient is not None:
            report.language = recipient.preferred_language
        from apps.alerts.site import PROJECT_WARD, classify_stored_ward

        kind = classify_stored_ward(report.ward)
        if kind in ("blank", "project"):
            report.ward = PROJECT_WARD
        report.save()
        if resolved:
            report.matched_indicators.set(resolved)
        return report
    except IntegrityError:
        raise
    except Exception:
        return None


def _reporter_key(report) -> str:
    return (getattr(report, "reporter_phone_hash", "") or "").strip()


def _reporter_ref(report) -> str:
    key = _reporter_key(report)
    return key[:8] if key else ""


def _distinct_reporters(reports):
    """One qualifying report per registered phone, grouped by ward.

    The key is the HMAC of the canonical E.164 number, so USSD and WhatsApp
    forms of the same number match. A report with no hash is not a person.
    """

    best = {}
    for report in reports:
        key = _reporter_key(report)
        ward = (getattr(report, "ward", "") or "").strip()
        if not key or not ward:
            continue
        if getattr(report, "audio_review", "") == "awaiting":
            continue
        current = best.get((ward, key))
        rank = (int(report.confidence or 0), -report.pk)
        if current is None or rank > current[0]:
            best[(ward, key)] = (rank, report)
    grouped = {}
    for (ward, _key), (_rank, report) in best.items():
        grouped.setdefault(ward, []).append((report.pk, _reporter_ref(report)))
    return grouped


def corroboration(now=None, ward=None):
    """Count distinct phones in the 12-hour window, separately per ward.

    The decision layer raises one step only when water is rising. Retired
    dummy indicators and future timestamps cannot provide corroboration.
    """

    moment = now or timezone.now()
    hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
    min_confidence = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
    since = moment - timedelta(hours=hours)
    reports_qs = IksReport.objects.filter(reported_at__gte=since, reported_at__lte=moment, indicator__isnull=False, indicator__active=True)
    if ward is not None:
        reports_qs = reports_qs.filter(ward=ward)
    reports = list(reports_qs.select_related("indicator"))
    qualifying = [report for report in reports if report.confidence >= min_confidence]
    strong = [report for report in reports if report.confidence >= 4]
    grouped = _distinct_reporters(qualifying)
    if grouped:
        strongest = max(grouped, key=lambda name: len(grouped[name]))
        people = grouped[strongest]
    else:
        strongest = ""
        people = []
    support_count = len(people)
    representative_ids = [report_id for report_id, _ref in people]
    if reports:
        priority = "noted"
        reason = (
            f"Support from {support_count} distinct registered reporter(s)"
            f"{f' in {strongest}' if strongest else ''} "
            f"over the last {hours:g} h, at confidence {min_confidence} or higher. "
            "Repeated messages from the same registered number count once. "
            "Two or more qualifying reporters raise the risk one step only while water rises. "
            "This is not a measured probability, "
            "and a registered phone is not proof of a different person. "
            "Reports alone do not create a warning."
        )
    else:
        priority = "none"
        reason = (
            f"No classified community reports in the last {hours:g} h. "
            "Sensor risk is unchanged."
        )
    return {
        "priority": priority,
        "report_count": len(reports),
        "qualifying_report_count": support_count,
        "qualifying_reporter_count": support_count,
        "support_count": support_count,
        "risk_adjusted": False,
        "min_reports_used": True,
        "strong_report_count": len(strong),
        "window_hours": hours,
        "min_reports": int(getattr(settings, "IKS_CORROBORATION_MIN_REPORTS", 2)),
        "min_confidence": min_confidence,
        "reason": reason,
        "indicators": sorted({report.indicator.name_en for report in reports}),
        "report_ids": [report.pk for report in reports],
        "qualifying_report_ids": representative_ids,
        "qualifying_reporter_refs": [
            {"report_id": report_id, "reporter_ref": ref}
            for report_id, ref in people
        ],
    }


def explain_report_effect(report, now=None):
    """Current eligibility versus any saved decision that named this report.

    Current eligibility is not a claim that an alert already changed.
    """

    moment = now or timezone.now()
    hours = float(getattr(settings, "IKS_CORROBORATION_HOURS", 12))
    min_reports = int(getattr(settings, "IKS_CORROBORATION_MIN_REPORTS", 2))
    min_confidence = int(getattr(settings, "IKS_CORROBORATION_MIN_CONFIDENCE", 3))
    since = moment - timedelta(hours=hours)
    blocking = []
    notes = []
    key = _reporter_key(report)
    ward = (report.ward or "").strip()
    in_window = report.reported_at is not None and since <= report.reported_at <= moment
    if report.indicator_id is None:
        blocking.append({
            "code": "unclassified",
            "text": "No classified indicator is stored, so this report cannot corroborate.",
        })
    if report.indicator_id and not report.indicator.active:
        blocking.append({"code":"retired_indicator", "text":"This historical sign is retired and cannot corroborate new decisions."})
    if report.media_type == "audio" and report.audio_review == "awaiting":
        blocking.append({
            "code": "unreviewed_audio",
            "text": "The voice note is waiting for a person to classify it. Audio alone does not count.",
        })
    if not key:
        blocking.append({
            "code": "missing_identity",
            "text": "No registered phone identity is stored, so this report is not counted as an independent reporter.",
        })
    if not in_window:
        blocking.append({
            "code": "outside_window",
            "text": f"The report time is outside the {hours:g} hour corroboration window.",
        })
    if report.indicator_id and int(report.confidence or 0) < min_confidence:
        blocking.append({
            "code": "confidence",
            "text": f"Confidence {report.confidence} is below {min_confidence}.",
        })
    if not ward:
        blocking.append({
            "code": "ward_missing",
            "text": "No ward is stored, so the report cannot join a station's corroboration.",
        })
    counts = not blocking
    if counts:
        peers = [
            other
            for other in IksReport.objects.filter(
                reported_at__gte=since,
                indicator__isnull=False,
                indicator__active=True,
                reported_at__lte=moment,
                ward=ward,
                reporter_phone_hash=key,
                confidence__gte=min_confidence,
            ).exclude(audio_review="awaiting")
        ]
        peers.sort(key=lambda other: (-int(other.confidence or 0), other.reported_at, other.pk))
        chosen = peers[0] if peers else report
        if chosen.pk != report.pk:
            counts = False
            blocking.append({
                "code": "duplicate_reporter",
                "text": "This registered number is already counted on another report in the same ward. A repeat does not add a person.",
            })
        else:
            notes.append({
                "code": "ward_scope",
                "text": (
                    f"Eligible as one registered reporter in ward {ward}. "
                    "Another ward does not add to this count. "
                    "The same sign from a different registered number can count. "
                    "This is not proof against two SIM cards."
                ),
            })
    historical = []
    try:
        from apps.forecasting.models import RiskAssessment

        saved = RiskAssessment.objects.filter(contributing_report_ids__contains=[report.pk]).order_by("-created_at")[:8]
        for row in saved:
            applied = bool(row.corroboration_applied)
            historical.append({
                "device_id": row.device_id,
                "evaluated_at": row.created_at.isoformat(),
                "sensor_level": row.sensor_risk_level or None,
                "resulting_level": row.risk_level or None,
                "step_applied": applied,
                "rule": "historical_step" if applied else "evidence_only",
                "rule_note": (
                    "Recorded with a one-step corroboration adjustment."
                    if applied
                    else "Recorded as evidence. The sensor level was not adjusted."
                ),
            })
    except Exception:
        historical = []
    if counts:
        summary = (
            "Qualifies for the support count now. "
            "Two or more distinct qualifying reporters can raise risk one step while water is rising. "
            "The count is not a measured probability."
        )
    else:
        summary = "Does not qualify for the support count now. The sensor risk is unchanged."
    return {
        "current_eligibility": "counts" if counts else "does_not_count",
        "summary": summary,
        "blocking_reasons": blocking,
        "notes": notes,
        "historical": historical,
        "window_hours": hours,
        "min_reporters": min_reports,
        "min_confidence": min_confidence,
    }


def handle_ussd(text: str, phone: str, service_code: str = "", session_id: str = "") -> str:
    from .menus import ussd_turn
    return ussd_turn(text, phone, session_id=session_id)


def parse_whatsapp_text(text: str):
    tokens = (text or "").strip().split()
    if len(tokens) < 2:
        raise ReportError(
            "Send: indicator confidence, for example R1 4. "
            "Tumirai: chiratidzo chivimbo, semuenzaniso R1 4."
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
            "Indicator was not recognised. Send the code from the register, such as R1."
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


def confirmation(indicator, confidence, media_kind="", media_note=""):
    indicators = list(indicator) if isinstance(indicator, (list, tuple)) else [indicator]
    names_sn = ", ".join(item.name_sn for item in indicators)
    names_en = ", ".join(item.name_en for item in indicators)
    media_sn = ""
    media_en = ""
    if media_kind == IksReport.MEDIA_IMAGE:
        media_sn = "Mufananidzo wagamuchirwa. "
        media_en = "Photo received. "
    elif media_kind == IksReport.MEDIA_AUDIO:
        media_sn = "Izwi ragamuchirwa. "
        media_en = "Voice note received. "
    note = f" {media_note}" if media_note else ""
    return (
        f"{media_sn}Chirevo chachengetwa: {names_sn}, chivimbo {confidence}. "
        f"{media_en}Report saved: {names_en}, confidence {confidence}. "
        "A reviewer will see it beside the sensor readings."
        f"{note}"
    )


def unclassified_reply(media_kind="", media_note=""):
    """Polite reply when the words do not match a known indicator."""

    media_en = ""
    media_sn = ""
    if media_kind == IksReport.MEDIA_IMAGE:
        media_en = "We received your photo. "
        media_sn = "Tawana mufananidzo wenyu. "
    elif media_kind == IksReport.MEDIA_AUDIO:
        media_en = "We received your voice note. "
        media_sn = "Tawana izwi renyu. "
    note = f" {media_note}" if media_note else ""
    return (
        "MuzaGuard: Thank you. Your message is saved for a coordinator to review. "
        "It did not match a known flood sign. "
        f"{media_en}"
        "You can type what you see, or send a code and a confidence from 1 to 5, "
        "for example R1 4. "
        "Maita basa. Chirevo chenyu chachengetwa kuti murongi aone. "
        "Hatina kuwana chiratidzo. "
        f"{media_sn}"
        "Munogona kunyora zvamunoona, kana kodhi nechivimbo 1-5, semuenzaniso R1 4."
        f"{note}"
    )


def whatsapp_help_message():
    """Bilingual reply when a message is not an indicator code plus confidence."""

    codes = [indicator.code for indicator in active_indicators()[:4]]
    listed = ", ".join(codes) if codes else "R1"
    return (
        "MuzaGuard: Send an indicator code and a confidence from 1 to 5, "
        "for example R1 4. "
        "Tumirai chiratidzo nechivimbo kubva pa 1 kusvika pa 5, semuenzaniso R1 4. "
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


def _starts_with_known_indicator(text: str) -> bool:
    """True when the message is the old ``indicator confidence`` format.

    A code with a bad confidence still takes this path, so it is rejected
    instead of being saved with the free-text default.
    """

    tokens = (text or "").strip().split()
    if len(tokens) < 2:
        return False
    if find_indicator(tokens[0]) is not None:
        return True
    if len(tokens) >= 3 and find_indicator(" ".join(tokens[:-1])) is not None:
        return True
    return False


def _peel_coordinates(text: str):
    """Drop a trailing ``latitude longitude`` pair when both values have a decimal."""

    tokens = (text or "").strip().split()
    if len(tokens) < 2 or "." not in tokens[-2] or "." not in tokens[-1]:
        return text, None
    try:
        lat = float(tokens[-2])
        lng = float(tokens[-1])
    except ValueError:
        return text, None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return text, None
    return " ".join(tokens[:-2]).strip(), Point(lng, lat, srid=4326)


def _indicators_from_codes(codes):
    by_code = {}
    for indicator in active_indicators():
        code = getattr(indicator, "code", "")
        if isinstance(indicator, Indicator):
            by_code[code] = indicator
    return [by_code[code] for code in codes if code in by_code]


def interpret_observation(text: str):
    """Turn a message into indicators, a confidence, a location, and a kind.

    ``kind`` is ``code`` (the ``indicator confidence`` format), ``keywords``
    (one or more dictionary matches), or ``unclassified``.

    Free text with no number uses ``DEFAULT_FREE_TEXT_CONFIDENCE`` (3).
    A code with a confidence outside 1-5 raises ``ReportError``.
    """

    cleaned = (text or "").strip()
    if _starts_with_known_indicator(cleaned):
        indicator, confidence, location = parse_whatsapp_text(cleaned)
        if not 1 <= int(confidence) <= 5:
            raise ReportError(whatsapp_help_message())
        return [indicator], int(confidence), location, "code"

    body, location = _peel_coordinates(cleaned)
    codes = match_indicator_codes(body)
    confidence = extract_confidence(body)
    indicators = _indicators_from_codes(codes)
    if indicators:
        return indicators, confidence, location, "keywords"
    return [], confidence, location, "unclassified"


def _extension_for(mime: str, kind: str) -> str:
    cleaned = (mime or "").split(";")[0].strip().lower()
    if cleaned == "image/png":
        return "png"
    if cleaned == "image/webp":
        return "webp"
    if cleaned == "image/gif":
        return "gif"
    if cleaned in {"audio/mpeg", "audio/mp3"}:
        return "mp3"
    if cleaned in {"audio/mp4", "audio/aac"}:
        return "m4a"
    if cleaned in {"audio/wav", "audio/x-wav"}:
        return "wav"
    if kind == IksReport.MEDIA_AUDIO:
        return "ogg"
    return "jpg"


def transcribe_audio(data: bytes, mime: str) -> str:
    """Turn a voice note into text when an STT key is configured. Otherwise return nothing."""

    import os

    key = (getattr(settings, "OPENAI_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")).strip()
    if not key or not data:
        return ""
    model = getattr(settings, "IKS_STT_MODEL", "") or os.environ.get("IKS_STT_MODEL", "") or "whisper-1"
    try:
        import requests

        response = requests.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            files={"file": ("note.ogg", data, mime or "audio/ogg")},
            data={"model": model},
            timeout=20,
        )
    except Exception:
        logger.warning("Voice transcription was not available.")
        return ""
    if not response.ok:
        logger.warning("Voice transcription was refused (HTTP %s).", response.status_code)
        return ""
    try:
        text = response.json().get("text") or ""
    except Exception:
        return ""
    return str(text).strip()


def _store_incoming_media(report, *, media_id: str, kind: str, fallback_mime: str) -> str:
    """Save bytes on the report. Return a short note when the file is not stored."""

    if not (media_id or "").strip():
        return "The attachment was not included."
    try:
        data, fetched_mime = download_whatsapp_media(media_id)
    except WhatsAppMediaError as exc:
        logger.warning("WhatsApp attachment was not stored: %s", exc.message)
        return exc.message
    mime = (fetched_mime or fallback_mime or "").split(";")[0].strip().lower()
    if kind == IksReport.MEDIA_IMAGE and not mime.startswith("image/"):
        mime = fallback_mime or "image/jpeg"
    if kind == IksReport.MEDIA_AUDIO and not mime.startswith("audio/"):
        mime = fallback_mime or "audio/ogg"
    safe_id = "".join(character for character in media_id if character.isalnum())[:40] or "file"
    IksMedia.objects.create(
        report=report,
        kind=kind,
        content_type=mime,
        filename=f"whatsapp-{safe_id}.{_extension_for(mime, kind)}",
        size=len(data),
        data=data,
    )
    report.media_mime_type = mime
    report.media_url = ""
    report.save(update_fields=["media_mime_type", "media_url"])
    return ""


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
    submitted_at=None,
    language="",
):
    """Save a WhatsApp observation.

    ``indicator confidence`` still works. Other text is matched with the
    keyword dictionary. Text or a photo or voice note that matches nothing
    is saved as unclassified for a coordinator, with the original words kept.
    A shared pin with no words is still refused. Document and video messages
    are refused by the webhook before they reach this function.
    """

    from .trusted import REJECTION, trusted_recipient

    wamid = (message_id or "").strip()
    if wamid:
        existing = IksReport.objects.filter(whatsapp_message_id=wamid).first()
        if existing is not None:
            raise DuplicateWhatsAppMessage(existing)

    clean_text = (text or "").strip()
    kind_media = media_type if media_type in (IksReport.MEDIA_IMAGE, IksReport.MEDIA_AUDIO) else IksReport.MEDIA_NONE
    if not clean_text and kind_media == IksReport.MEDIA_NONE:
        raise ReportError(whatsapp_help_message())
    if trusted_recipient(phone) is None:
        raise ReportError(REJECTION)

    indicators = []
    confidence = DEFAULT_FREE_TEXT_CONFIDENCE
    mode = "unclassified"
    parsed_location = location
    if clean_text:
        try:
            indicators, confidence, loc, mode = interpret_observation(clean_text)
        except ReportError:
            raise ReportError(whatsapp_help_message()) from None
        if loc is not None:
            parsed_location = loc

    when = reported_at
    if isinstance(when, str):
        when = parse_datetime(when)

    try:
        if kind_media == IksReport.MEDIA_AUDIO and not indicators:
            mode = "unclassified"
        report = create_report(
            indicator=indicators[0] if indicators else None,
            matched_indicators=indicators,
            source=IksReport.SOURCE_WHATSAPP,
            confidence=confidence,
            location=parsed_location,
            reported_at=when,
            phone=phone,
            raw_message=clean_text,
            media_type=kind_media,
            media_url="",
            media_caption=media_caption or clean_text,
            media_mime_type=media_mime_type,
            whatsapp_message_id=wamid or None,
            submitted_at=submitted_at,
        )
    except IntegrityError:
        existing = IksReport.objects.filter(whatsapp_message_id=wamid).first() if wamid else None
        if existing is not None:
            raise DuplicateWhatsAppMessage(existing)
        raise
    if report is None:
        raise ReportError(
            "MuzaGuard could not save that report. Please send it again. "
            "Hatina kukwanisa kuchengeta chirevo. Tumirai zvakare."
        )

    media_note = ""
    if kind_media != IksReport.MEDIA_NONE:
        media_note = _store_incoming_media(
            report,
            media_id=media_url,
            kind=kind_media,
            fallback_mime=media_mime_type,
        )
    if kind_media == IksReport.MEDIA_AUDIO and report.indicator_id is None:
        stored = report.media_files.order_by("-pk").first()
        transcript = ""
        if stored is not None and stored.data:
            transcript = transcribe_audio(bytes(stored.data), stored.content_type)
        if not transcript:
            transcript = (media_caption or clean_text or "").strip()
        if transcript:
            found, heard_confidence, _, heard_mode = interpret_observation(transcript)
            if found and heard_mode != "unclassified":
                report.indicator = found[0]
                report.confidence = heard_confidence
                report.audio_review = "transcribed"
                report.raw_message = transcript[:2000]
                report.group = found[0].category
                report.save(
                    update_fields=["indicator", "confidence", "audio_review", "raw_message", "group"]
                )
                report.matched_indicators.set(found)
                indicators = found
                mode = heard_mode

    if mode == "unclassified":
        return report, unclassified_reply(media_kind=kind_media, media_note=media_note)
    return report, confirmation(
        indicators, confidence, media_kind=kind_media, media_note=media_note
    )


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
                elif msg_type == "interactive":
                    answer = message.get("interactive") or {}
                    text = ((answer.get("list_reply") or answer.get("button_reply") or {}).get("id")) or ""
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

                submitted_at = None
                raw_stamp = message.get("timestamp")
                if raw_stamp not in (None, ""):
                    try:
                        from datetime import datetime, timezone as dt_timezone

                        submitted_at = datetime.fromtimestamp(int(raw_stamp), tz=dt_timezone.utc)
                    except (TypeError, ValueError, OSError):
                        submitted_at = None
                messages.append(
                    {
                        "phone": phone,
                        "text": text,
                        "submitted_at": submitted_at,
                        "reported_at": None,
                        "message_type": msg_type,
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

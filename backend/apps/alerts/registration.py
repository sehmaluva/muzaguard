"""Self-registration for alert recipients.

The questions are the same on every channel, in this order: language, full
name, ward, village, self-declared role, then privacy consent. Ward and role
options live in this file so a coordinator can add a ward in one place.

``community_role`` is what the person says they are. It is not a dashboard
login and it does not change who can approve or send warnings. The routing
role on the recipient (primary, secondary, community) stays as it was.
"""

from __future__ import annotations

import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.onboarding import (
    SMS_PART_LIMIT,
    USSD_SCREEN_LIMIT,
    iks_instruction_sentence,
    privacy_notice_sentence,
    ussd_privacy_screen,
)

LANG_ENGLISH = "en"
LANG_SHONA = "sn"

STEP_LANGUAGE = "language"
STEP_NAME = "name"
STEP_WARD = "ward"
STEP_VILLAGE = "village"
STEP_ROLE = "role"
STEP_CONSENT = "consent"
STEP_DONE = "done"

STATUS_IN_PROGRESS = "in_progress"
STATUS_COMPLETE = "complete"

WARD_1 = "ward_1"
WARD_OTHER = "other"

ROLE_MEMBER = "community_member"
ROLE_RESIDENT = "resident"
ROLE_NGO = "ngo_partner"
ROLE_HEAD = "village_head"
ROLE_COORDINATOR = "ward_coordinator"
ROLE_IKS_PROVIDER = "iks_provider"
# Alert recipients only. They receive warnings and cannot file trusted IKS reports.
ALERT_ONLY_ROLES = frozenset({ROLE_MEMBER, ROLE_RESIDENT, ROLE_NGO, ""})

# Numbered choices. ``aliases`` are extra spellings accepted on SMS.
WARDS = (
    {
        "key": WARD_1,
        "number": "1",
        "label_en": "Chadereka Ward 1",
        "label_sn": "Chadereka Ward 1",
        "aliases": (
            "ward 1",
            "ward1",
            "ward one",
            "ward 1 chadereka",
            "chadereka ward 1",
            "chadereka ward1",
            "chadereka",
        ),
    },
    {
        "key": WARD_OTHER,
        "number": "2",
        "label_en": "Other",
        "label_sn": "Imwe",
        "aliases": ("other", "imwe", "other ward"),
    },
)

COMMUNITY_ROLES = (
    {
        "key": ROLE_MEMBER,
        "number": "1",
        "label_en": "Resident",
        "label_sn": "Munhu wemunharaunda",
        "aliases": ("community", "community member", "member", "resident", "munhu", "munhu wemunharaunda"),
    },
    {
        "key": ROLE_NGO,
        "number": "5",
        "label_en": "NGO partner",
        "label_sn": "Mubatsiri weNGO",
        "aliases": ("ngo", "ngo partner", "partner"),
    },
    {
        "key": ROLE_HEAD,
        "number": "2",
        "label_en": "Village headman",
        "label_sn": "Sabhuku",
        "aliases": ("village head", "village headman", "headman", "head", "sabhuku"),
    },
    {
        "key": ROLE_COORDINATOR,
        "number": "3",
        "label_en": "Chief",
        "label_sn": "Ishe",
        "aliases": ("chief", "ward coordinator", "coordinator", "murongi", "murongi weward"),
    },
    {
        "key": ROLE_IKS_PROVIDER,
        "number": "4",
        "label_en": "IKS provider",
        "label_sn": "Mupi weIKS",
        "aliases": ("iks provider", "iks", "focal person", "focal"),
    },
)

# Shown on SMS, USSD, and WhatsApp. Privileged numbers are not accepted there.
SELF_SERVICE_ROLES = tuple(item for item in COMMUNITY_ROLES if item["key"] == ROLE_MEMBER)

WARD_CHOICES = tuple((item["key"], item["label_en"]) for item in WARDS)
COMMUNITY_ROLE_CHOICES = tuple((item["key"], item["label_en"]) for item in COMMUNITY_ROLES)

NAME_MIN = 2
NAME_MAX = 60
VILLAGE_MIN = 2
VILLAGE_MAX = 60

_SMS_KEYWORDS = {"reg", "register", "join", "nyoresa", "start", "signup"}
_STOP_WORDS = {"stop", "unregister", "kanzura", "quit", "cancel"}
_RESTART_WORDS = {"menu", "restart"}
_START_WORDS = {"hi", "hello", "hey", "hie", "register", "join", "nyoresa", "start", "signup", "reg"}
_UPDATE_WORDS = {"update"}
_TEXT_TYPES = {"text", ""}


def _is_shona(language: str) -> bool:
    return language == LANG_SHONA


def _label(item: dict, language: str) -> str:
    return item["label_sn"] if _is_shona(language) else item["label_en"]


def ward_label(key: str, language: str = LANG_ENGLISH) -> str:
    for item in WARDS:
        if item["key"] == key:
            return _label(item, language)
    return key or ""


def community_role_label(key: str, language: str = LANG_ENGLISH) -> str:
    for item in COMMUNITY_ROLES:
        if item["key"] == key:
            return _label(item, language)
    return key or ""


def _numbered(items, language: str) -> str:
    return "\n".join(f"{item['number']} {_label(item, language)}" for item in items)


def _match_listed(raw: str, items) -> str | None:
    text = " ".join((raw or "").split()).casefold().strip(" .")
    if not text:
        return None
    for item in items:
        names = {
            item["number"],
            item["key"],
            item["label_en"].casefold(),
            item["label_sn"].casefold(),
            *(alias.casefold() for alias in item["aliases"]),
        }
        if text in names:
            return item["key"]
    return None


def match_ward(raw: str) -> str | None:
    return _match_listed(raw, WARDS)


def match_community_role(raw: str) -> str | None:
    return _match_listed(raw, COMMUNITY_ROLES)


def match_self_service_role(raw: str) -> str | None:
    """Self-registration can only store a community member."""

    if match_community_role(raw) == ROLE_MEMBER:
        return ROLE_MEMBER
    return None


def clean_person_name(raw: str) -> str:
    text = " ".join((raw or "").replace("*", " ").split())
    if not NAME_MIN <= len(text) <= NAME_MAX:
        return ""
    return text


def clean_village(raw: str) -> str:
    text = " ".join((raw or "").replace("*", " ").split())
    for suffix in (" village", " musha"):
        if text.casefold().endswith(suffix):
            text = text[: -len(suffix)].strip()
    if not VILLAGE_MIN <= len(text) <= VILLAGE_MAX:
        return ""
    return text


def match_language(raw: str) -> str | None:
    token = (raw or "").strip().split()
    if not token:
        return None
    word = token[0].strip(" .").casefold()
    letters = re.sub(r"[^a-z]", "", word)
    if word == "1" or letters in {"en", "english"}:
        return LANG_ENGLISH
    if word == "2" or letters in {"sn", "shona", "chishona"}:
        return LANG_SHONA
    return None


def _accepted(raw: str) -> bool:
    token = (raw or "").strip().split()
    if not token:
        return False
    return token[0].strip(" .") == "1"


def language_prompt() -> str:
    return "MuzaGuard flood warnings.\n1 English\n2 ChiShona"


def question(step: str, language: str, *, invalid: bool = False) -> str:
    shona = _is_shona(language)
    if step == STEP_NAME:
        if invalid:
            return (
                "Zita rinofanira kuva mavara 2-60.\nNyorai zita renyu rizere:"
                if shona
                else "Name must be 2-60 characters.\nEnter your full name:"
            )
        return "Nyorai zita renyu rizere (2-60):" if shona else "Enter your full name (2-60 characters):"
    if step == STEP_WARD:
        head = "Pindurai 1 kana 2." if shona and invalid else "Sarudzai ward." if shona else "Reply 1 or 2." if invalid else "Choose your ward."
        return f"{head}\n{_numbered(WARDS, language)}"
    if step == STEP_VILLAGE:
        if invalid:
            return (
                "Musha unofanira kuva mavara 2-60.\nNyorai musha wenyu:"
                if shona
                else "Village must be 2-60 characters.\nEnter your village:"
            )
        return "Nyorai musha wenyu (2-60):" if shona else "Enter your village (2-60 characters):"
    if step == STEP_ROLE:
        head = (
            "Pindurai 1. Mukana weIKS unopiwa neadmin."
            if shona and invalid
            else "Munonyoreswa semunhu wemunharaunda. Admin anopa IKS."
            if shona
            else "Reply 1. An admin assigns IKS access."
            if invalid
            else "You register as a community member. An admin assigns IKS access."
        )
        return f"{head}\n{_numbered(SELF_SERVICE_ROLES, language)}"
    return language_prompt()


def consent_prompt(language: str) -> str:
    """Privacy notice plus the instruction to press 1. WhatsApp and SMS use this."""

    notice = privacy_notice_sentence(language)
    if _is_shona(language):
        return f"{notice}\n\nPindurai 1 kuti mubvume."
    return f"{notice}\n\nReply 1 to accept."


def _as_con(body: str) -> str:
    if body.startswith("CON ") or body.startswith("END "):
        return body
    return f"CON {body}"


def ussd_confirmation(language: str, *, name: str, ward: str, village: str, masked_phone: str) -> str:
    """END screen: masked phone, name, ward, village, and how to stop.

    The screen stays within 182 characters. Long names and villages are
    shortened so the phone mask and the STOP line still fit.
    """

    ward_name = ward_label(ward, language)
    if _is_shona(language):
        prefix = "END Makanyoreswa. "
        suffix = f". {masked_phone}. STOP/KANZURA kunomisa."
    else:
        prefix = "END Registered. "
        suffix = f". {masked_phone}. STOP/KANZURA stops warnings."
    shown_name = name
    shown_village = village
    screen = f"{prefix}{shown_name}, {ward_name}, {shown_village}{suffix}"
    while len(screen) > USSD_SCREEN_LIMIT and (len(shown_name) > 1 or len(shown_village) > 1):
        if len(shown_name) >= len(shown_village) and len(shown_name) > 1:
            shown_name = shown_name[:-1]
        elif len(shown_village) > 1:
            shown_village = shown_village[:-1]
        screen = f"{prefix}{shown_name}, {ward_name}, {shown_village}{suffix}"
    if len(screen) > USSD_SCREEN_LIMIT:
        screen = screen[:USSD_SCREEN_LIMIT]
    return screen


def _check_prompt_lengths() -> None:
    samples = [language_prompt(), consent_prompt(LANG_ENGLISH), consent_prompt(LANG_SHONA)]
    for language in (LANG_ENGLISH, LANG_SHONA):
        for step in (STEP_NAME, STEP_WARD, STEP_VILLAGE, STEP_ROLE):
            samples.append(question(step, language, invalid=False))
            samples.append(question(step, language, invalid=True))
        samples.append(ussd_privacy_screen(language))
    for body in samples:
        screen = body if body.startswith(("CON ", "END ")) else _as_con(body)
        # Consent sentences are sent on WhatsApp and SMS, not as a USSD screen.
        if body.startswith(privacy_notice_sentence(LANG_ENGLISH)[:24]) or body.startswith(
            privacy_notice_sentence(LANG_SHONA)[:24]
        ):
            continue
        if len(screen) > USSD_SCREEN_LIMIT:
            raise ValueError(f"Registration screen is {len(screen)} characters; limit is {USSD_SCREEN_LIMIT}.")


_check_prompt_lengths()


def _command_token(text: str) -> str:
    parts = (text or "").strip().split()
    if not parts:
        return ""
    return re.sub(r"[^a-z]", "", parts[0].casefold())


def ussd_registration_screen(extra_parts, phone: str, language: str) -> str:
    """One USSD screen for the answers collected so far.

    Africa's Talking sends the whole session again, joined with ``*``.
    Nothing is stored until the person accepts, so a dropped session starts
    over. An invalid answer is skipped when a later answer is already in the
    string; otherwise the same question is shown again.
    """

    answers = [part.strip() for part in (extra_parts or [])]
    cursor = 0
    collected: dict[str, str] = {}
    order = (STEP_NAME, STEP_WARD, STEP_VILLAGE, STEP_ROLE, STEP_CONSENT)

    def _take(step: str):
        nonlocal cursor
        if cursor >= len(answers):
            return None
        value = answers[cursor]
        cursor += 1
        return value

    for step in order:
        value = _take(step)
        if value is None:
            if step == STEP_CONSENT:
                return ussd_privacy_screen(language)
            return _as_con(question(step, language))
        while True:
            parsed = _parse_ussd_step(step, value)
            if parsed:
                collected[step] = parsed
                break
            value = _take(step)
            if value is None:
                if step == STEP_CONSENT:
                    return ussd_privacy_screen(language)
                return _as_con(question(step, language, invalid=True))

    from apps.alerts.models import AlertRecipient

    recipient = save_completed_registration(
        phone=phone,
        name=collected[STEP_NAME],
        ward=collected[STEP_WARD],
        village=collected[STEP_VILLAGE],
        community_role=ROLE_MEMBER,
        language=language,
        source=AlertRecipient.REG_USSD,
        channel=AlertRecipient.CHANNEL_SMS,
    )
    if recipient is None:
        if _is_shona(language):
            return "END Nhamba haina kuwanikwa. Edzai zvakare."
        return "END A phone number is required. Please try again."
    return ussd_confirmation(
        language,
        name=recipient.name,
        ward=recipient.ward,
        village=recipient.village,
        masked_phone=recipient.phone_masked,
    )


def _parse_ussd_step(step: str, value: str) -> str:
    if step == STEP_NAME:
        return clean_person_name(value)
    if step == STEP_WARD:
        return match_ward(value) or ""
    if step == STEP_VILLAGE:
        return clean_village(value)
    if step == STEP_ROLE:
        return match_self_service_role(value) or ""
    if step == STEP_CONSENT:
        return "1" if _accepted(value) else ""
    return ""


def save_completed_registration(
    *,
    phone: str,
    name: str,
    ward: str,
    village: str,
    community_role: str,
    language: str,
    source: str,
    channel: str,
):
    """Store a finished self-registration.

    The routing ``role`` is set only when the row is new, and only to
    community. The community role is always a community member. Village head,
    ward coordinator, and IKS provider are assigned later in the directory.
    """

    from apps.alerts.models import AlertRecipient
    from apps.alerts.phones import normalize_phone

    normalized = normalize_phone(phone)
    if not normalized:
        return None
    recipient = AlertRecipient.objects.filter(phone_number=normalized).first()
    created = recipient is None
    if created:
        recipient = AlertRecipient(
            role=AlertRecipient.ROLE_COMMUNITY,
            preferred_channel=channel,
            registered_via=source,
            is_active=True,
        )
        recipient.set_phone(normalized)
    recipient.name = name
    recipient.ward = ward
    recipient.village = village
    recipient.community_role = ROLE_MEMBER
    recipient.preferred_language = language if language in dict(AlertRecipient.LANG_CHOICES) else LANG_ENGLISH
    recipient.registration_status = AlertRecipient.STATUS_COMPLETE
    recipient.registration_step = AlertRecipient.STEP_DONE
    recipient.consent_at = timezone.now()
    recipient.is_active = True
    recipient.save()
    return recipient


def _stop_reply() -> str:
    return (
        "MuzaGuard: Unsubscribed from flood warnings. "
        "Reply REG or NYORESA to join again. "
        "Nhamba yenyu yadzimwa. Tumirai REG kana NYORESA kunyoresa zvakare."
    )


def completion_text(recipient) -> str:
    language = recipient.preferred_language
    role = community_role_label(recipient.community_role, language)
    details = _details_sentence(recipient)
    how = iks_instruction_sentence(language)
    if _is_shona(language):
        return (
            f"Makanyoreswa. {details} Basa: {role} (haripi mukana wedashboard). "
            f"{how} STOP kana KANZURA kunomisa yambiro."
        )
    return (
        f"You are registered. {details} Role: {role}. IKS reporting needs an admin. "
        f"{how} STOP or KANZURA stops warnings."
    )


def already_registered_text(recipient) -> str:
    details = _details_sentence(recipient)
    if _is_shona(recipient.preferred_language):
        return (
            f"MuzaGuard: Makanyoreswa kare. {details} "
            "Tumirai update kuti muchinje ruzivo. STOP kana KANZURA kunomisa."
        )
    return (
        f"MuzaGuard: You are registered. {details} "
        "Send update to change your details. STOP or KANZURA stops warnings."
    )


def _details_sentence(recipient) -> str:
    language = recipient.preferred_language
    ward = ward_label(recipient.ward, language) or "—"
    village = recipient.village or "—"
    name = recipient.name or "—"
    masked = recipient.phone_masked or "—"
    if _is_shona(language):
        return f"{name}, {ward}, {village}. Nhamba {masked}."
    return f"{name}, {ward}, {village}. Phone {masked}."


def prompt_for(recipient) -> str:
    step = recipient.registration_step or STEP_LANGUAGE
    language = recipient.preferred_language or LANG_ENGLISH
    if step == STEP_LANGUAGE:
        return language_prompt()
    if step == STEP_CONSENT:
        return consent_prompt(language)
    if step == STEP_DONE:
        return already_registered_text(recipient)
    return question(step, language)


def _please_use_text(recipient) -> str:
    if (recipient.registration_step or STEP_LANGUAGE) == STEP_LANGUAGE:
        return "Please reply with text.\nPindurai nemashoko."
    if _is_shona(recipient.preferred_language):
        return "Pindurai nemashoko."
    return "Please reply with text."


def _open_whatsapp_flow(recipient, normalized: str):
    from apps.alerts.models import AlertRecipient

    if recipient is None:
        recipient = AlertRecipient(
            role=AlertRecipient.ROLE_COMMUNITY,
            preferred_channel=AlertRecipient.CHANNEL_WHATSAPP,
            preferred_language=LANG_ENGLISH,
            registered_via=AlertRecipient.REG_WHATSAPP,
            is_active=True,
            name="",
            village="",
        )
        recipient.set_phone(normalized)
    recipient.is_active = True
    recipient.registration_status = AlertRecipient.STATUS_IN_PROGRESS
    recipient.registration_step = AlertRecipient.STEP_LANGUAGE
    recipient.consent_at = None
    recipient.name = ""
    recipient.ward = ""
    recipient.village = ""
    recipient.community_role = ""
    recipient.last_inbound_message_id = ""
    try:
        recipient.save()
    except IntegrityError:
        recipient = AlertRecipient.objects.filter(phone_number=normalized).first()
        if recipient is None:
            raise
        return _open_whatsapp_flow(recipient, normalized)
    return recipient


def _apply_whatsapp_answer(recipient, text: str, message_id: str) -> str:
    step = recipient.registration_step or STEP_LANGUAGE
    language = recipient.preferred_language or LANG_ENGLISH
    raw = " ".join((text or "").split())
    if message_id:
        recipient.last_inbound_message_id = message_id

    if step == STEP_LANGUAGE:
        chosen = match_language(raw)
        if not chosen:
            recipient.save()
            return language_prompt()
        recipient.preferred_language = chosen
        recipient.registration_step = STEP_NAME
        recipient.save()
        return question(STEP_NAME, chosen)

    if step == STEP_NAME:
        name = clean_person_name(raw)
        if not name:
            recipient.save()
            return question(STEP_NAME, language, invalid=True)
        recipient.name = name
        recipient.registration_step = STEP_WARD
        recipient.save()
        return question(STEP_WARD, language)

    if step == STEP_WARD:
        ward = match_ward(raw)
        if not ward:
            recipient.save()
            return question(STEP_WARD, language, invalid=True)
        recipient.ward = ward
        recipient.registration_step = STEP_VILLAGE
        recipient.save()
        return question(STEP_VILLAGE, language)

    if step == STEP_VILLAGE:
        village = clean_village(raw)
        if not village:
            recipient.save()
            return question(STEP_VILLAGE, language, invalid=True)
        recipient.village = village
        recipient.registration_step = STEP_ROLE
        recipient.save()
        return question(STEP_ROLE, language)

    if step == STEP_ROLE:
        community_role = match_self_service_role(raw)
        if not community_role:
            recipient.save()
            return question(STEP_ROLE, language, invalid=True)
        recipient.community_role = community_role
        recipient.registration_step = STEP_CONSENT
        recipient.save()
        return consent_prompt(language)

    if step == STEP_CONSENT:
        if not _accepted(raw):
            recipient.save()
            return consent_prompt(language)
        recipient.registration_status = recipient.STATUS_COMPLETE
        recipient.registration_step = recipient.STEP_DONE
        recipient.consent_at = timezone.now()
        recipient.is_active = True
        recipient.save()
        return completion_text(recipient)

    recipient.registration_step = STEP_LANGUAGE
    recipient.registration_status = recipient.STATUS_IN_PROGRESS
    recipient.save()
    return language_prompt()


def handle_whatsapp_turn(*, phone: str, text: str, message_id: str = "", message_type: str = "text"):
    """Registration reply, or None when the message is an observation.

    While a registration is in progress and the person is still subscribed,
    a message is an answer. ``menu`` and ``restart`` start the questions
    again. ``stop`` and ``kanzura`` opt out at any step.
    """

    from apps.alerts.models import AlertRecipient
    from apps.alerts.phones import normalize_phone
    from apps.alerts.services import deactivate_recipient

    normalized = normalize_phone(phone)
    if not normalized:
        return None
    message_type = (message_type or "text").lower()
    is_text = message_type in _TEXT_TYPES
    token = _command_token(text) if is_text else ""

    if is_text and token in _STOP_WORDS:
        deactivate_recipient(normalized)
        return {"action": "unregister", "reply": _stop_reply(), "saved": True, "recipient": None}

    with transaction.atomic():
        recipient = (
            AlertRecipient.objects.select_for_update().filter(phone_number=normalized).first()
        )
        if is_text and token in _RESTART_WORDS:
            recipient = _open_whatsapp_flow(recipient, normalized)
            return {
                "action": "register",
                "reply": language_prompt(),
                "saved": True,
                "recipient": recipient,
            }

        in_progress = (
            recipient is not None and recipient.registration_status == AlertRecipient.STATUS_IN_PROGRESS
        )
        if in_progress and recipient.is_active:
            if message_id and message_id == recipient.last_inbound_message_id:
                return {
                    "action": "register",
                    "reply": prompt_for(recipient),
                    "saved": True,
                    "recipient": recipient,
                }
            if not is_text or not (text or "").strip():
                return {
                    "action": "register",
                    "reply": f"{prompt_for(recipient)}\n{_please_use_text(recipient)}",
                    "saved": True,
                    "recipient": recipient,
                }
            reply = _apply_whatsapp_answer(recipient, text, message_id)
            action = "register"
            if recipient.registration_status == AlertRecipient.STATUS_COMPLETE:
                action = "registered"
            return {"action": action, "reply": reply, "saved": True, "recipient": recipient}

        if is_text and token in _UPDATE_WORDS and recipient is not None:
            if recipient.registration_status == AlertRecipient.STATUS_COMPLETE or in_progress:
                recipient = _open_whatsapp_flow(recipient, normalized)
                return {
                    "action": "register",
                    "reply": language_prompt(),
                    "saved": True,
                    "recipient": recipient,
                }

        if is_text and token in _START_WORDS:
            if recipient is not None and recipient.registration_status == AlertRecipient.STATUS_COMPLETE:
                if not recipient.is_active:
                    recipient.is_active = True
                    recipient.save(update_fields=["is_active", "updated_at"])
                return {
                    "action": "already_registered",
                    "reply": already_registered_text(recipient),
                    "saved": True,
                    "recipient": recipient,
                }
            if in_progress and recipient is not None and not recipient.is_active:
                recipient.is_active = True
                recipient.save(update_fields=["is_active", "updated_at"])
                return {
                    "action": "register",
                    "reply": prompt_for(recipient),
                    "saved": True,
                    "recipient": recipient,
                }
            recipient = _open_whatsapp_flow(recipient, normalized)
            return {
                "action": "register",
                "reply": language_prompt(),
                "saved": True,
                "recipient": recipient,
            }

    return None


def _peel_language_word(text: str) -> tuple[str, str | None]:
    tokens = (text or "").split()
    if not tokens:
        return "", None
    last = re.sub(r"[^a-z]", "", tokens[-1].casefold())
    if last in {"shona", "chishona", "sn"}:
        return " ".join(tokens[:-1]).strip(), LANG_SHONA
    if last in {"english", "en"}:
        return " ".join(tokens[:-1]).strip(), LANG_ENGLISH
    return text.strip(), None


def parse_sms_registration(text: str):
    """Parse ``REG Name, Ward, Village`` or return None when it is not a join message.

    A dict with ``ok`` False means the keyword was recognised but the details
    were not. ``ok`` True carries name, ward, village, community_role, language.
    """

    raw = (text or "").strip()
    token = _command_token(raw)
    if token not in _SMS_KEYWORDS:
        return None
    language = LANG_SHONA if token == "nyoresa" else LANG_ENGLISH
    pieces = raw.split(None, 1)
    rest = pieces[1].strip(" :,-") if len(pieces) > 1 else ""
    rest, trailing_language = _peel_language_word(rest)
    if trailing_language and token != "nyoresa":
        language = trailing_language
    fields = [part.strip() for part in re.split(r"[,;]", rest) if part.strip()]
    kept = []
    for field in fields:
        if re.sub(r"[^a-z]", "", field.casefold()) in {"shona", "chishona", "sn"}:
            if token != "nyoresa":
                language = LANG_SHONA
            continue
        if re.sub(r"[^a-z]", "", field.casefold()) in {"english", "en"}:
            continue
        kept.append(field)
    keyword = "NYORESA" if token == "nyoresa" else token.upper()
    if len(kept) < 3:
        return {"ok": False, "language": language, "keyword": keyword}

    name = clean_person_name(kept[0])
    ward = match_ward(kept[1])
    village_parts = kept[2:]
    if len(village_parts) >= 2 and match_community_role(village_parts[-1]):
        # A typed role is not trusted access. It is dropped.
        village_parts = village_parts[:-1]
    community_role = ROLE_MEMBER
    village = clean_village(" ".join(village_parts))
    if not name or not ward or not village:
        return {"ok": False, "language": language, "keyword": keyword}
    return {
        "ok": True,
        "language": language,
        "keyword": keyword,
        "name": name,
        "ward": ward,
        "village": village,
        "community_role": community_role,
    }


def sms_format_example(language: str, keyword: str = "REG") -> str:
    notice = privacy_notice_sentence(language)
    word = keyword or "REG"
    if _is_shona(language):
        return (
            f"MuzaGuard: Tumirai {word} Zita, Ward, Musha. "
            f"Muenzaniso: NYORESA Tendai Moyo, Ward 1, Mapurazi village. "
            "Munonyoreswa semunhu wemunharaunda. Admin anopa IKS. "
            f"Kutumira {word} kunoreva kuti munobvuma chiziviso ichi: {notice}"
        )
    return (
        f"MuzaGuard: Send {word} Name, Ward, Village. "
        "Example: REG Tendai Moyo, Ward 1, Mapurazi village. "
        "You are registered as a community member. An admin assigns IKS access. "
        f"Sending {word} means you accept this notice: {notice}"
    )


def sms_success_reply(recipient, keyword: str) -> str:
    notice = privacy_notice_sentence(recipient.preferred_language)
    details = _details_sentence(recipient)
    role = community_role_label(recipient.community_role, recipient.preferred_language)
    word = keyword or "REG"
    if _is_shona(recipient.preferred_language):
        consent = f"Kutumira {word} kunoreva kuti munobvuma chiziviso ichi: {notice}"
        return (
            f"Makanyoreswa. {details} Basa: {role} (haripi mukana wedashboard). "
            f"{consent} STOP kana KANZURA kunomisa yambiro."
        )
    consent = f"Sending {word} means you accept this notice: {notice}"
    return (
        f"You are registered. {details} Role: {role}. IKS reporting needs an admin. "
        f"{consent} STOP or KANZURA stops warnings."
    )


def split_sms(text: str, limit: int = SMS_PART_LIMIT) -> list[str]:
    """Break a reply into parts a handset can show as separate SMS messages."""

    remaining = " ".join((text or "").split())
    if not remaining:
        return []
    parts: list[str] = []
    while remaining:
        if len(remaining) <= limit:
            parts.append(remaining)
            break
        cut = remaining.rfind(" ", 0, limit + 1)
        if cut < 40:
            cut = limit
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return parts

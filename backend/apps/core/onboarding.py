"""Registration notices for WhatsApp, SMS, and USSD.

Edit the text here. Every channel says the same things, in the language the
person chose:

- This is MuzaGuard flood early warning for Chadereka Ward 1.
- They will receive flood warnings that a coordinator has approved, by SMS
  or WhatsApp, in that language.
- They can report an indigenous-knowledge observation by typing what they
  see, or by sending an indicator code and a confidence from 1 to 5.
  WhatsApp also accepts a photo or a voice note.
- The phone number is stored encrypted, shown only in masked form, used only
  for flood warnings, not shared, and only an administrator can change it.
- STOP or KANZURA stops the messages.

USSD screens stay within 182 characters, which is the usual handset limit.
The last USSD screen is a short END line. SMS is sent as separate parts of
at most 160 characters so a handset can show each part on its own.
"""

from __future__ import annotations

USSD_SCREEN_LIMIT = 182
SMS_PART_LIMIT = 160

LANG_ENGLISH = "en"
LANG_SHONA = "sn"


def _language(language: str) -> str:
    return LANG_SHONA if str(language or "").strip().lower() in {"sn", "shona"} else LANG_ENGLISH


# USSD registration, shown in order. The last item is the END screen and is
# sent only after the person accepts. Each string includes the CON or END
# prefix that Africa's Talking expects, and each one is at most 182 characters.
_USSD_SCREENS = {
    LANG_ENGLISH: (
        "CON MuzaGuard flood early warning, Chadereka Ward 1. Coordinator-approved warnings by SMS, in English. Type what you see, or a code and 1-5. WhatsApp: photo or voice note.\n1 Next",
        "CON Your number is stored encrypted and shown masked. Used only for flood warnings, not shared. Only admins can change it.\n1 Accept",
        "END Registered for Chadereka Ward 1. STOP or KANZURA stops warnings.",
    ),
    LANG_SHONA: (
        "CON MuzaGuard yambiro yemafashamo, Chadereka Ward 1. Yambiro dzakatenderwa nemurongi neSMS muChiShona. Tumirai zvamunoona, kana kodhi ne 1-5. WhatsApp: mufananidzo kana izwi.\n1 Enda",
        "CON Nhamba yenyu inochengetwa yakavanzika, inoratidzwa yakafukidzwa. Inoshandiswa yambiro chete, haishambadzwi. Admin chete anogona kuichinja.\n1 Bvumai",
        "END Makanyoreswa muChadereka Ward 1. STOP kana KANZURA kunomisa yambiro.",
    ),
}

# SMS parts. Each part is one SMS of at most 160 characters.
_SMS_PARTS = {
    LANG_ENGLISH: (
        "MuzaGuard flood early warning for Chadereka Ward 1. You are registered for coordinator-approved flood warnings by SMS, in English.",
        "Type what you see, or send a code and confidence 1-5 (example river_muddy 4). WhatsApp also accepts a photo or voice note.",
        "Your number is stored encrypted, shown only masked, used only for flood warnings, and not shared. Only admins can change it.",
        "Reply STOP or KANZURA to stop these warnings.",
    ),
    LANG_SHONA: (
        "MuzaGuard yambiro yemafashamo yeChadereka Ward 1. Makanyoreswa kugamuchira yambiro dzakatenderwa nemurongi, neSMS, muChiShona.",
        "Tumirai zvamunoona, kana kodhi nechivimbo 1-5 (muenzaniso river_muddy 4). WhatsApp inogamuchira mufananidzo kana izwi.",
        "Nhamba yenyu inochengetwa yakavanzika, inoratidzwa yakafukidzwa, yambiro chete, uye haishambadzwi. Admin chete anogona kuichinja.",
        "Tumirai STOP kana KANZURA kuti mumise yambiro idzi.",
    ),
}


def _check_lengths() -> None:
    for language, screens in _USSD_SCREENS.items():
        for screen in screens:
            if len(screen) > USSD_SCREEN_LIMIT:
                raise ValueError(
                    f"USSD {language} screen is {len(screen)} characters; limit is {USSD_SCREEN_LIMIT}."
                )
    for language, parts in _SMS_PARTS.items():
        for part in parts:
            if len(part) > SMS_PART_LIMIT:
                raise ValueError(
                    f"SMS {language} part is {len(part)} characters; limit is {SMS_PART_LIMIT}."
                )


_check_lengths()


def ussd_registration_screens(language: str) -> tuple[str, str, str]:
    """Three USSD screens: two CON notices, then a short END confirmation."""

    return _USSD_SCREENS[_language(language)]


def ussd_privacy_screen(language: str) -> str:
    """The USSD consent screen. The person presses 1 to accept."""

    return ussd_registration_screens(language)[1]


def sms_registration_parts(language: str) -> tuple[str, ...]:
    """SMS notice split into parts of at most 160 characters."""

    return _SMS_PARTS[_language(language)]


def privacy_notice_sentence(language: str) -> str:
    """Privacy sentence shared by SMS consent and the WhatsApp consent step."""

    return sms_registration_parts(language)[2]


def iks_instruction_sentence(language: str) -> str:
    """How to send an indigenous-knowledge report, in the chosen language."""

    return sms_registration_parts(language)[1]


def whatsapp_registration_notice(language: str) -> str:
    """One WhatsApp message. The same facts as the SMS parts, with blank lines."""

    return "\n\n".join(sms_registration_parts(language))


def registration_notice(language: str, channel: str) -> str:
    """Full notice for a channel. USSD returns the short END screen only.

    The USSD conversation shows the longer screens first. Call
    ``ussd_registration_screens`` for those. This helper is the single
    message used once registration is complete, and the full notice for
    WhatsApp and SMS.
    """

    channel_name = (channel or "").strip().lower()
    if channel_name == "ussd":
        return ussd_registration_screens(language)[-1]
    if channel_name == "sms":
        return "\n".join(sms_registration_parts(language))
    return whatsapp_registration_notice(language)

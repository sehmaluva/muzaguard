"""Meta WhatsApp Business Cloud API integration with automatic mock fallback.

When WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID are configured, the official
Meta Graph API (POST https://graph.facebook.com/{version}/{phone_number_id}/messages)
is called. Otherwise outbound WhatsApp messages are logged and a realistic fake response
(with a Meta wamid.HBg... message ID) is returned, allowing local demos and offline testing.
"""

import json
import logging
import os
import uuid
import urllib.request
import urllib.error

from django.conf import settings

from apps.core.phone_crypto import mask_phone, redact_phones

logger = logging.getLogger(__name__)


class MockMetaWhatsAppClient:
    """Mock client for local testing and environments without Meta credentials."""

    def send_interactive(self, phone_number: str, interactive: dict) -> dict:
        return self.send_message(phone_number, "[interactive]")

    def send_message(self, phone_number: str, message: str) -> dict:
        wamid = f"wamid.HBgL{uuid.uuid4().hex[:24].upper()}"
        logger.info(
            "[MOCK META WHATSAPP] To %s (wamid: %s)",
            mask_phone(phone_number) or "[redacted-phone]",
            wamid,
        )
        return {
            "messaging_product": "whatsapp",
            "contacts": [{"input": phone_number, "wa_id": phone_number.lstrip("+")}],
            "messages": [{"id": wamid}],
            "sandbox_message_id": wamid,
        }


def normalize_api_version(api_version: str | None) -> str:
    """Normalize Meta Graph API version strings (e.g. '26.0', 'v26', 'v26.0') to 'vXX.X' format."""
    raw = str(api_version or "").strip().strip("/")
    if not raw:
        return "v26.0"
    num_part = raw[1:] if raw.lower().startswith("v") else raw
    parts = num_part.split(".")
    if len(parts) == 1 and parts[0].isdigit():
        return f"v{parts[0]}.0"
    elif len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"v{parts[0]}.{parts[1]}"
    return "v26.0"


class _MetaCloudWhatsAppClient:
    """Live client executing REST calls against the Meta WhatsApp Business Cloud API."""

    def __init__(
        self, access_token: str, phone_number_id: str, api_version: str = "v26.0"
    ):
        self.access_token = str(access_token or "").strip()
        self.phone_number_id = "".join(
            character for character in str(phone_number_id or "") if character.isdigit()
        )
        self.api_version = normalize_api_version(api_version)
        self.endpoint = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"

    def send_message(self, phone_number: str, message: str) -> dict:
        # Meta requires phone numbers without '+' in international format (digits only)
        digits = "".join(character for character in phone_number if character.isdigit())
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": digits,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": message,
            },
        }

        return self._send_payload(payload)

    def send_interactive(self, phone_number: str, interactive: dict) -> dict:
        return self._send_payload({
            "messaging_product": "whatsapp", "recipient_type": "individual",
            "to": "".join(c for c in phone_number if c.isdigit()),
            "type": "interactive", "interactive": interactive,
        })

    def _send_payload(self, payload):
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        req = urllib.request.Request(
            self.endpoint, data=data, headers=headers, method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=12) as response:
                result = json.loads(response.read().decode("utf-8"))
                messages = result.get("messages", [])
                wamid = (
                    messages[0].get("id")
                    if messages and isinstance(messages[0], dict)
                    else None
                )
                result["sandbox_message_id"] = wamid
                return result
        except urllib.error.HTTPError as exc:
            error_body = redact_phones(exc.read().decode("utf-8", errors="replace"))
            logger.error("Meta WhatsApp Cloud API error: %s (%s)", exc.code, error_body)
            raise RuntimeError(
                f"Meta WhatsApp API returned HTTP {exc.code}: {error_body}"
            ) from None
        except urllib.error.URLError as exc:
            logger.error("Meta WhatsApp Cloud API connection failed: %s", exc.reason)
            raise RuntimeError(
                f"Meta WhatsApp API connection failed: {exc.reason}"
            ) from exc


class MetaWhatsAppClient:
    """Delegate to the live Meta Cloud API client or Mock client based on configuration."""

    def __init__(self):
        access_token = str(
            getattr(
                settings,
                "WHATSAPP_ACCESS_TOKEN",
                os.environ.get("WHATSAPP_ACCESS_TOKEN", ""),
            )
            or ""
        ).strip()
        phone_number_id = str(
            getattr(
                settings,
                "WHATSAPP_PHONE_NUMBER_ID",
                os.environ.get("WHATSAPP_PHONE_NUMBER_ID", ""),
            )
            or ""
        ).strip()
        api_version = str(
            getattr(
                settings,
                "WHATSAPP_API_VERSION",
                os.environ.get("WHATSAPP_API_VERSION", "v26.0"),
            )
            or "v26.0"
        ).strip()

        if access_token and phone_number_id:
            try:
                self._client = _MetaCloudWhatsAppClient(
                    access_token, phone_number_id, api_version
                )
                self.using_mock = False
            except Exception:
                logger.warning(
                    "Meta WhatsApp Cloud client initialization failed; using mock client."
                )
                self._client = MockMetaWhatsAppClient()
                self.using_mock = True
        else:
            self._client = MockMetaWhatsAppClient()
            self.using_mock = True

    def send_message(self, phone_number: str, message: str) -> dict:
        return self._client.send_message(phone_number, message)

    def send_interactive(self, phone_number: str, interactive: dict) -> dict:
        return self._client.send_interactive(phone_number, interactive)

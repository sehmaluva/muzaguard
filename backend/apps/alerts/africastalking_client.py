"""Africa's Talking SMS integration with automatic mock fallback.

When both Africa's Talking credentials are configured, the official SDK is
used. Otherwise outbound SMS is logged and a realistic fake response is
returned, allowing local demos and tests without network access.
"""

import logging
import os
import uuid

from django.conf import settings

from apps.core.phone_crypto import mask_phone, redact_phones

logger = logging.getLogger(__name__)


class MockAfricasTalkingClient:
    def send_sms(self, phone_number: str, message: str) -> dict:
        message_id = f"AT-MOCK-{uuid.uuid4().hex[:16].upper()}"
        logger.info("Mock Africa's Talking SMS to %s", mask_phone(phone_number) or "[redacted-phone]")
        return {
            "SMSMessageData": {
                "Message": "Sent",
                "Recipients": [{"number": phone_number, "status": "Sent", "statusCode": 101, "messageId": message_id}],
            },
            "sandbox_message_id": message_id,
        }


class _SdkAfricasTalkingClient:
    def __init__(self, username: str, api_key: str, sender_id: str | None = None):
        import africastalking

        self.username = str(username or "").strip()
        self.api_key = str(api_key or "").strip()
        self.sender_id = str(sender_id or "").strip() or None
        africastalking.initialize(self.username, self.api_key)
        self.sms = africastalking.SMS

    def send_sms(self, phone_number: str, message: str) -> dict:
        kwargs = {}
        # Africa's Talking Sandbox forbids alphanumeric sender IDs
        if self.sender_id and self.username.lower() != "sandbox":
            kwargs["sender_id"] = self.sender_id
        try:
            return self.sms.send(message, [phone_number], **kwargs)
        except Exception as exc:
            logger.error("Africa's Talking SMS API error: %s", redact_phones(str(exc)))
            raise


class AfricasTalkingClient:
    """Delegate to the real SDK or the mock based on configured credentials."""

    def __init__(self):
        provider = (
            getattr(settings, "SMS_PROVIDER", os.environ.get("SMS_PROVIDER", "")) or ""
        ).lower().strip()
        username = (
            getattr(
                settings,
                "AFRICASTALKING_USERNAME",
                os.environ.get("AFRICASTALKING_USERNAME", ""),
            )
            or ""
        ).strip()
        api_key = (
            getattr(
                settings,
                "AFRICASTALKING_API_KEY",
                os.environ.get("AFRICASTALKING_API_KEY", ""),
            )
            or ""
        ).strip()
        sender_id = getattr(
            settings, "AFRICASTALKING_SENDER_ID", os.environ.get("AFRICASTALKING_SENDER_ID")
        )

        if provider == "mock":
            logger.info("SMS_PROVIDER is set to 'mock'; using mock Africa's Talking client.")
            self._client = MockAfricasTalkingClient()
            self.using_mock = True
        elif username and api_key:
            try:
                self._client = _SdkAfricasTalkingClient(username, api_key, sender_id)
                self.using_mock = False
            except Exception as exc:
                logger.warning(
                    "Africa's Talking SDK initialization failed (%s); using mock client.",
                    exc,
                )
                self._client = MockAfricasTalkingClient()
                self.using_mock = True
        else:
            self._client = MockAfricasTalkingClient()
            self.using_mock = True

    def send_sms(self, phone_number: str, message: str) -> dict:
        return self._client.send_sms(phone_number, message)

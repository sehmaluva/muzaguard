"""Africa's Talking SMS integration with automatic mock fallback.

When both Africa's Talking credentials are configured, the official SDK is
used. Otherwise outbound SMS is logged and a realistic fake response is
returned, allowing local demos and tests without network access.
"""

import logging
import os
import uuid

from django.conf import settings

logger = logging.getLogger(__name__)


class MockAfricasTalkingClient:
    def send_sms(self, phone_number: str, message: str) -> dict:
        message_id = f"AT-MOCK-{uuid.uuid4().hex[:16].upper()}"
        logger.info("Mock Africa's Talking SMS to %s: %s", phone_number, message)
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

        africastalking.initialize(username, api_key)
        self.sms = africastalking.SMS
        self.sender_id = sender_id

    def send_sms(self, phone_number: str, message: str) -> dict:
        kwargs = {"sender_id": self.sender_id} if self.sender_id else {}
        return self.sms.send(message, [phone_number], **kwargs)


class AfricasTalkingClient:
    """Delegate to the real SDK or the mock based on configured credentials."""

    def __init__(self):
        username = getattr(settings, "AFRICASTALKING_USERNAME", os.environ.get("AFRICASTALKING_USERNAME", ""))
        api_key = getattr(settings, "AFRICASTALKING_API_KEY", os.environ.get("AFRICASTALKING_API_KEY", ""))
        sender_id = getattr(settings, "AFRICASTALKING_SENDER_ID", os.environ.get("AFRICASTALKING_SENDER_ID"))
        if username and api_key:
            try:
                self._client = _SdkAfricasTalkingClient(username, api_key, sender_id)
                self.using_mock = False
            except ImportError:
                logger.warning("Africa's Talking SDK is unavailable; using mock client.")
                self._client = MockAfricasTalkingClient()
                self.using_mock = True
        else:
            self._client = MockAfricasTalkingClient()
            self.using_mock = True

    def send_sms(self, phone_number: str, message: str) -> dict:
        return self._client.send_sms(phone_number, message)

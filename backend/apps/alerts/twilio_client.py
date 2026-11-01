"""Twilio SMS integration with automatic mock fallback.

When TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN credentials are configured (and
TWILIO_FROM_PHONE_NUMBER), the Twilio REST API is used. Otherwise outbound SMS
is logged and a realistic fake response (with Twilio SM... message SID) is
returned, allowing local demos and tests without external network credentials.
"""

import logging
import os
import uuid

from django.conf import settings

from apps.core.phone_crypto import mask_phone

logger = logging.getLogger(__name__)


class MockTwilioClient:
    def send_sms(self, phone_number: str, message: str) -> dict:
        message_id = f"SM{uuid.uuid4().hex[:32]}"
        logger.info("[MOCK TWILIO SMS] To %s (SID: %s)", mask_phone(phone_number) or "[redacted-phone]", message_id)
        return {
            "sid": message_id,
            "status": "queued",
            "to": phone_number,
            "body": message,
            "sandbox_message_id": message_id,
        }


class _SdkTwilioClient:
    def __init__(self, account_sid: str, auth_token: str, from_number: str):
        from twilio.rest import Client

        self.client = Client(account_sid, auth_token)
        self.from_number = from_number

    def send_sms(self, phone_number: str, message: str) -> dict:
        result = self.client.messages.create(
            to=phone_number,
            from_=self.from_number,
            body=message,
        )
        return {
            "sid": result.sid,
            "status": result.status,
            "to": result.to,
            "body": result.body,
            "sandbox_message_id": result.sid,
        }


class TwilioClient:
    """Delegate to real Twilio SDK or mock based on configured credentials."""

    def __init__(self):
        account_sid = getattr(settings, "TWILIO_ACCOUNT_SID", os.environ.get("TWILIO_ACCOUNT_SID", ""))
        auth_token = getattr(settings, "TWILIO_AUTH_TOKEN", os.environ.get("TWILIO_AUTH_TOKEN", ""))
        from_number = getattr(
            settings,
            "TWILIO_FROM_PHONE_NUMBER",
            os.environ.get("TWILIO_FROM_PHONE_NUMBER", "+15550001234"),
        )
        if account_sid and auth_token:
            try:
                self._client = _SdkTwilioClient(account_sid, auth_token, from_number)
                self.using_mock = False
            except Exception:
                logger.warning("Twilio SDK unavailable or connection error; using mock client.")
                self._client = MockTwilioClient()
                self.using_mock = True
        else:
            self._client = MockTwilioClient()
            self.using_mock = True

    def send_sms(self, phone_number: str, message: str) -> dict:
        return self._client.send_sms(phone_number, message)

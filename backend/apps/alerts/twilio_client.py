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
    def __init__(self, account_sid: str, auth_token: str, from_number: str, messaging_service_sid: str = ""):
        from twilio.rest import Client

        self.client = Client(account_sid, auth_token)
        self.from_number = from_number
        self.messaging_service_sid = messaging_service_sid

    def send_sms(self, phone_number: str, message: str) -> dict:
        payload = {"to": phone_number, "body": message}
        if self.messaging_service_sid:
            payload["messaging_service_sid"] = self.messaging_service_sid
        else:
            payload["from_"] = self.from_number
        result = self.client.messages.create(**payload)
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
        account_sid = getattr(settings, "TWILIO_ACCOUNT_SID", "") or ""
        auth_token = getattr(settings, "TWILIO_AUTH_TOKEN", "") or ""
        from_number = getattr(settings, "TWILIO_FROM_NUMBER", "") or ""
        messaging_sid = getattr(settings, "TWILIO_MESSAGING_SERVICE_SID", "") or ""
        if account_sid and auth_token and (from_number or messaging_sid):
            try:
                self._client = _SdkTwilioClient(account_sid, auth_token, from_number, messaging_sid)
                self.using_mock = False
            except Exception:
                logger.warning("Twilio SDK could not start.")
                self._client = None
                self.using_mock = True
        else:
            self._client = None
            self.using_mock = True

    def send_sms(self, phone_number: str, message: str) -> dict:
        if self._client is None:
            raise RuntimeError(
                "Twilio is selected but TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and a sender are not set."
            )
        return self._client.send_sms(phone_number, message)

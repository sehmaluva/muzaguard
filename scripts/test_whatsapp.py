#!/usr/bin/env python3
"""Interactive diagnostic and test utility for Meta WhatsApp Cloud API in Muzaguard.

Usage:
    python scripts/test_whatsapp.py check
    python scripts/test_whatsapp.py send <phone_number> [optional_message]
    python scripts/test_whatsapp.py webhook <phone_number> <message_text>

The webhook command POSTs a signed Meta Cloud API payload to the local
webhook. Set WHATSAPP_APP_SECRET so the signature matches the server.
"""

import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request

# Setup Django environment
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

try:
    import django
    django.setup()
    from django.conf import settings
    from apps.alerts.whatsapp_client import MetaWhatsAppClient
except Exception as e:
    print(f"Error bootstrapping Django: {e}")
    sys.exit(1)


def check_meta_account():
    print("=" * 65)
    print("Muzaguard: Meta WhatsApp Business Cloud API Diagnostic")
    print("=" * 65)

    token = getattr(settings, "WHATSAPP_ACCESS_TOKEN", "")
    phone_id = getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
    api_version = getattr(settings, "WHATSAPP_API_VERSION", "v21.0")
    verify_token = getattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
    app_secret = getattr(settings, "WHATSAPP_APP_SECRET", "")

    print(f"• Phone Number ID:      {phone_id or '(NOT CONFIGURED)'}")
    print(f"• API Version:          {api_version}")
    print(f"• Webhook Verify Token: {'SET' if verify_token else '(NOT CONFIGURED)'}")
    print(f"• App Secret Present:   {'YES' if app_secret else 'NO'}")
    print(f"• Token Present:        {'YES (' + token[:12] + '...)' if token else 'NO'}")
    print("-" * 65)

    if not token or not phone_id:
        print("⚠️  WHATSAPP_ACCESS_TOKEN or WHATSAPP_PHONE_NUMBER_ID is missing in .env.")
        print("    Outbound alerts will run in MOCK mode (simulated wamid).")
        return False

    # Check against Meta Graph API
    url = f"https://graph.facebook.com/{api_version}/{phone_id}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    print(f"Checking connection to: {url} ...")

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print("✅ Token is VALID and active!")
            print(f"   - Display Phone: {data.get('display_phone_number', 'N/A')}")
            print(f"   - Verified Name: {data.get('verified_name', 'N/A')}")
            print(f"   - Quality Rating: {data.get('quality_rating', 'N/A')}")
            return True
    except urllib.error.HTTPError as exc:
        raw_err = exc.read().decode("utf-8", errors="replace")
        print(f"❌ Meta API Returned HTTP {exc.code}:")
        try:
            err_json = json.loads(raw_err).get("error", {})
            message = err_json.get("message", raw_err)
            code = err_json.get("code")
            subcode = err_json.get("error_subcode")
            print(f"   Error Code:    {code} (subcode: {subcode})")
            print(f"   Error Message: {message}")
            if subcode == 463 or "Session has expired" in message:
                print("\n👉 ACTION REQUIRED: Your temporary Meta access token has expired.")
                print("   1. Go to https://developers.facebook.com/apps")
                print("   2. Open your App -> WhatsApp -> API Setup")
                print("   3. Copy the fresh 'Temporary access token'")
                print("   4. Paste it into backend/.env (WHATSAPP_ACCESS_TOKEN=...)")
        except Exception:
            print(f"   {raw_err}")
        return False
    except Exception as exc:
        print(f"⚠️  Network connection error: {exc}")
        print("   If you are running in a restricted sandbox, external HTTP is blocked.")
        return False


def send_test_message(phone_number: str, message: str = ""):
    from apps.core.phone_crypto import mask_phone

    text = message or (
        "🚨 Muzaguard Early Warning Test:\n"
        "River level test alert from Chadereka EOC. System operational."
    )
    print(f"\nAttempting outbound WhatsApp to {mask_phone(phone_number) or '[redacted-phone]'} ...")
    client = MetaWhatsAppClient()
    print(f"Using mock mode: {client.using_mock}")

    try:
        response = client.send_message(phone_number, text)
        print("✅ Message dispatched successfully!")
        print(json.dumps(response, indent=2))
    except Exception as exc:
        print(f"❌ Send failed: {exc}")
        if "131047" in str(exc) or "24 hours" in str(exc):
            print("\n👉 NOTE: Meta 24-hour rule: In WhatsApp Business API, free-form text can only")
            print("   be sent if the recipient has messaged the business number within the last 24h.")
            print("   Have the recipient send 'hi' to your WhatsApp Business number first.")
        elif "131030" in str(exc) or "not in allowed list" in str(exc):
            print("\n👉 NOTE: In Meta Development Mode, recipient phone numbers must be added")
            print("   to the 'To' test recipient list in the Meta Developer Dashboard (API Setup).")


def simulate_incoming_webhook(phone: str, text: str):
    """POST a signed Meta-format text message to the webhook."""

    from apps.core.phone_crypto import mask_phone

    digits = "".join(character for character in phone if character.isdigit())
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messaging_product": "whatsapp",
                            "messages": [
                                {
                                    "from": digits,
                                    "id": "wamid.LOCALTEST",
                                    "timestamp": "1710000000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        }
                    }
                ]
            }
        ],
    }
    raw = json.dumps(payload).encode("utf-8")
    secret = (getattr(settings, "WHATSAPP_APP_SECRET", "") or "").strip()
    headers = {"Content-Type": "application/json"}
    if secret:
        digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        headers["X-Hub-Signature-256"] = f"sha256={digest}"
    else:
        print("WHATSAPP_APP_SECRET is unset. The webhook accepts this only when DEBUG is true.")
    url = os.environ.get("WHATSAPP_WEBHOOK_URL", "http://127.0.0.1:8000/api/iks/whatsapp/")
    masked = mask_phone(phone) or "[redacted-phone]"
    print(f"\nPOST signed Meta payload to {url} as {masked}")
    request = urllib.request.Request(url, data=raw, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            body = response.read().decode("utf-8", errors="replace")
            print(f"HTTP {response.status}")
            print(body)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"HTTP {exc.code}")
        print(detail)
    except Exception as exc:
        print(f"Could not reach the webhook: {exc}")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return

    cmd = sys.argv[1].lower()
    if cmd == "check":
        check_meta_account()
    elif cmd == "send":
        if len(sys.argv) < 3:
            print("Error: Missing phone number. Usage: python scripts/test_whatsapp.py send <phone_number> [msg]")
            return
        phone = sys.argv[2]
        msg = sys.argv[3] if len(sys.argv) > 3 else ""
        send_test_message(phone, msg)
    elif cmd == "webhook":
        if len(sys.argv) < 4:
            print("Error: Missing arguments. Usage: python scripts/test_whatsapp.py webhook <phone> <text>")
            return
        phone = sys.argv[2]
        text = " ".join(sys.argv[3:])
        simulate_incoming_webhook(phone, text)
    else:
        print(f"Unknown command: {cmd}")
        print(__doc__)


if __name__ == "__main__":
    main()

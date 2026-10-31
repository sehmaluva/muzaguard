#!/usr/bin/env python3
"""Interactive diagnostic and test utility for Meta WhatsApp Cloud API in Muzaguard.

Usage:
    python scripts/test_whatsapp.py check
    python scripts/test_whatsapp.py send <phone_number> [optional_message]
    python scripts/test_whatsapp.py webhook <phone_number> <message_text>
"""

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

    print(f"• Phone Number ID:      {phone_id or '(NOT CONFIGURED)'}")
    print(f"• API Version:          {api_version}")
    print(f"• Webhook Verify Token: {verify_token or '(NOT CONFIGURED)'}")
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
    text = message or (
        "🚨 Muzaguard Early Warning Test:\n"
        "River level test alert from Chadereka EOC. System operational."
    )
    print(f"\nAttempting outbound WhatsApp to {phone_number} ...")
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
    from apps.iks.services import ingest_whatsapp_message, whatsapp_messages_from_payload
    from apps.alerts.models import AlertRecipient
    from apps.alerts.services import register_or_update_recipient, deactivate_recipient

    print(f"\nSimulating incoming WhatsApp webhook from {phone}: '{text}'")
    clean_cmd = text.strip().lower()

    try:
        if clean_cmd in ("register", "join", "nyoresa", "hi", "hello", "start", "menu"):
            is_shona = (clean_cmd == "nyoresa")
            chosen_lang = AlertRecipient.LANG_SHONA if is_shona else AlertRecipient.LANG_ENGLISH
            rec, created = register_or_update_recipient(
                phone=phone,
                source=AlertRecipient.REG_WHATSAPP,
                channel=AlertRecipient.CHANNEL_WHATSAPP,
                language=chosen_lang,
            )
            print(f"✅ Handled Registration: Recipient {'created' if created else 'updated'} ({rec.phone_masked}, {chosen_lang})")
        elif clean_cmd in ("stop", "unregister", "kanzura", "quit"):
            deactivate_recipient(phone)
            print(f"✅ Handled Unsubscribe: Recipient {phone} marked inactive.")
        else:
            report, reply = ingest_whatsapp_message(phone=phone, text=text)
            print(f"✅ Handled IKS Report: Indicator={report.indicator_id}, Confidence={report.confidence}")
            print(f"   Auto-reply: {reply}")
    except Exception as exc:
        if "connection to server at" in str(exc) or "Connection refused" in str(exc):
            print(f"⚠️  Database offline. In full environment with Postgres active, this would execute action: '{clean_cmd}'")
        else:
            print(f"❌ Failed to process webhook: {exc}")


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

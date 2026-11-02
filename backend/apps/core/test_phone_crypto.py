import logging

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, override_settings

from apps.core.http_security import production_https_settings
from apps.core.phone_crypto import (
    decrypt_phone,
    encrypt_phone,
    hash_phone,
    install_phone_log_redaction,
    mask_phone,
    normalize_phone,
    plan_legacy_phone,
    redact_phones,
)


@override_settings(PHONE_ENCRYPTION_KEY="test-encryption-secret", PHONE_HASH_KEY="test-hash-secret")
class PhoneCryptoTests(SimpleTestCase):
    def test_zimbabwe_numbers_normalise_to_the_same_e164(self):
        expected = "+263771234567"
        for raw in (
            "0771234567",
            "263771234567",
            "+263771234567",
            "+263 77 123 4567",
            "771234567",
            # Trunk 0 kept after the country code, as some gateways send it.
            "2630771234567",
            "+2630771234567",
            "263 077 123 4567",
        ):
            self.assertEqual(normalize_phone(raw), expected)

    def test_encryption_round_trip_and_mask(self):
        token = encrypt_phone("0771234567")
        self.assertNotIn("771234567", token)
        self.assertEqual(decrypt_phone(token), "+263771234567")
        self.assertEqual(mask_phone("0771234567"), "+263 77 *** **67")
        self.assertNotEqual(encrypt_phone("0771234567"), token)

    def test_keyed_hash_matches_across_formats_and_ignores_plaintext_sha256(self):
        first = hash_phone("0771234567")
        second = hash_phone("+263771234567")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)
        self.assertNotEqual(first, hash_phone("+263771234568"))
        with override_settings(PHONE_HASH_KEY="other-secret"):
            self.assertNotEqual(hash_phone("0771234567"), first)

    def test_key_rotation_decrypts_ciphertext_from_the_previous_key(self):
        previous = Fernet.generate_key().decode()
        current = Fernet.generate_key().decode()
        with override_settings(PHONE_ENCRYPTION_KEY=previous, PHONE_HASH_KEY="test-hash-secret"):
            token = encrypt_phone("+263771112233")
        with override_settings(
            PHONE_ENCRYPTION_KEY=f"{current},{previous}",
            PHONE_HASH_KEY="test-hash-secret",
        ):
            self.assertEqual(decrypt_phone(token), "+263771112233")
            rotated = encrypt_phone("+263771112233")
        with override_settings(PHONE_ENCRYPTION_KEY=current, PHONE_HASH_KEY="test-hash-secret"):
            self.assertEqual(decrypt_phone(rotated), "+263771112233")

    def test_legacy_plaintext_migrates_and_plain_sha256_does_not(self):
        import hashlib

        seen = set()
        migrated = plan_legacy_phone("0771112233", seen_hashes=seen)
        self.assertEqual(migrated.status, "migrated")
        self.assertEqual(decrypt_phone(migrated.ciphertext), "+263771112233")
        duplicate = plan_legacy_phone("+263771112233", seen_hashes=seen)
        self.assertEqual(duplicate.status, "duplicate")
        digest = hashlib.sha256(b"263771112233").hexdigest()
        legacy = plan_legacy_phone(digest)
        self.assertEqual(legacy.status, "unmigrated_sha256")
        self.assertEqual(legacy.legacy_sha256, digest)
        self.assertEqual(legacy.ciphertext, "")
        self.assertEqual(legacy.keyed_hash, "")
        self.assertEqual(plan_legacy_phone("not-a-phone").status, "invalid")
        self.assertEqual(plan_legacy_phone("").status, "empty")

    def test_log_records_do_not_keep_phone_numbers(self):
        install_phone_log_redaction()
        with self.assertLogs("apps.core.phone_crypto", level="INFO") as captured:
            logging.getLogger("apps.core.phone_crypto").info("calling %s", "+263771234567")
        rendered = "\n".join(captured.output)
        self.assertNotIn("+263771234567", rendered)
        self.assertNotIn("771234567", rendered)
        self.assertIn("[redacted-phone]", rendered)
        self.assertEqual(redact_phones("sms to +263771234567 failed"), "sms to [redacted-phone] failed")
        self.assertEqual(
            redact_phones("to 2630771112233 failed"),
            "to [redacted-phone] failed",
        )

    def test_production_https_settings_stay_off_in_debug(self):
        self.assertEqual(production_https_settings(True), {})
        secured = production_https_settings(False)
        self.assertTrue(secured["SECURE_SSL_REDIRECT"])
        self.assertGreaterEqual(secured["SECURE_HSTS_SECONDS"], 31536000)
        self.assertTrue(secured["SESSION_COOKIE_SECURE"])
        self.assertTrue(secured["CSRF_COOKIE_SECURE"])
        self.assertTrue(secured["SECURE_HSTS_INCLUDE_SUBDOMAINS"])
        self.assertTrue(secured["SECURE_HSTS_PRELOAD"])

    def test_production_refuses_to_encrypt_without_keys(self):
        from django.core.exceptions import ImproperlyConfigured

        with override_settings(
            DEBUG=False,
            TESTING=False,
            PHONE_KEYS_REQUIRED=True,
            PHONE_ENCRYPTION_KEY="",
            PHONE_HASH_KEY="",
        ):
            with self.assertRaises(ImproperlyConfigured):
                encrypt_phone("+263771234567")

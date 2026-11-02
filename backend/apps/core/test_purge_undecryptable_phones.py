from io import StringIO
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.gis.geos import Point
from django.core.management import call_command
from django.db import models
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.alerts.models import Alert, AlertDelivery, AlertRecipient
from apps.core.management.commands import purge_undecryptable_phones as purge_command
from apps.core.management.commands.purge_undecryptable_phones import (
    CannotBlank,
    blank_value,
    encrypted_phone_slots,
    mask_identifier,
)
from apps.core.models import AuditLog
from apps.core.phone_crypto import encrypt_phone
from apps.iks.models import IksReport, Indicator
from apps.iks.services import seed_indicators


FOREIGN_PHONE = "+263772220000"
KEPT_PHONE = "+263771110000"
REPORT_PHONE = "+263774440000"
DELIVERY_PHONE = "+263775550099"


def encrypt_with_foreign_key(raw_phone: str) -> str:
    foreign = Fernet.generate_key().decode()
    with override_settings(PHONE_ENCRYPTION_KEY=foreign, PHONE_HASH_KEY="test-hash-secret"):
        return encrypt_phone(raw_phone)


@override_settings(PHONE_ENCRYPTION_KEY="test-encryption-secret", PHONE_HASH_KEY="test-hash-secret")
class PurgeUndecryptablePhonesTests(TestCase):
    def setUp(self):
        seed_indicators()
        self.indicator = Indicator.objects.get(code="river_muddy")
        self.kept_recipient = AlertRecipient.objects.create(
            name="Current key",
            phone_number=KEPT_PHONE,
        )
        self.stale_recipient = AlertRecipient.objects.create(
            name="Lost key",
            phone_number="+263773330000",
        )
        self.stale_ciphertext = encrypt_with_foreign_key(FOREIGN_PHONE)
        self.stale_recipient.phone_ciphertext = self.stale_ciphertext
        self.stale_recipient.save(update_fields=["phone_ciphertext"])
        self.empty_recipient = AlertRecipient.objects.create(name="No phone")

        self.kept_report = self._report(KEPT_PHONE)
        self.stale_report = self._report(REPORT_PHONE)
        self.report_ciphertext = encrypt_with_foreign_key(FOREIGN_PHONE)
        self.stale_report.reporter_phone_ciphertext = self.report_ciphertext
        self.stale_report.reporter_phone_legacy_sha256 = "ab" * 32
        self.stale_report.save(
            update_fields=["reporter_phone_ciphertext", "reporter_phone_legacy_sha256"]
        )
        self.report_hash = self.stale_report.reporter_phone_hash

        self.alert = Alert.objects.create(
            device_id="PURGE-1",
            risk_level=Alert.RISK_HIGH,
            forecast_status=Alert.FORECAST_ML,
            explanation="Gauge rose.",
            message_sent="Move to higher ground.",
            recipient_phone=DELIVERY_PHONE,
        )
        self.alert.recipient_phone_ciphertext = encrypt_with_foreign_key(FOREIGN_PHONE)
        self.alert.save(update_fields=["recipient_phone_ciphertext"])
        self.delivery = AlertDelivery.objects.create(
            alert=self.alert,
            recipient_phone=DELIVERY_PHONE,
            channel="sms",
            status=AlertDelivery.STATUS_SENT,
            message_text="Move to higher ground.",
        )
        self.delivery.recipient_phone_ciphertext = encrypt_with_foreign_key(FOREIGN_PHONE)
        self.delivery.save(update_fields=["recipient_phone_ciphertext"])

    def _report(self, phone: str) -> IksReport:
        report = IksReport.objects.create(
            indicator=self.indicator,
            source=IksReport.SOURCE_USSD,
            location=Point(31.05, -16.40, srid=4326),
            reported_at=timezone.now(),
            confidence=3,
            notes="River colour changed.",
        )
        report.set_reporter_phone(phone)
        report.save(
            update_fields=[
                "reporter_phone_ciphertext",
                "reporter_phone_hash",
                "reporter_phone_legacy_sha256",
            ]
        )
        return report

    def _run(self, *args):
        stdout = StringIO()
        stderr = StringIO()
        call_command("purge_undecryptable_phones", *args, stdout=stdout, stderr=stderr)
        return stdout.getvalue(), stderr.getvalue()

    def _line(self, output: str, label: str) -> str:
        prefix = f"{label} "
        for line in output.splitlines():
            if line.startswith(prefix):
                return line
        self.fail(f"{label} missing from output:\n{output}")

    def _assert_no_secrets(self, output: str):
        for secret in (
            FOREIGN_PHONE,
            KEPT_PHONE,
            REPORT_PHONE,
            DELIVERY_PHONE,
            "772220000",
            "771110000",
            self.stale_ciphertext,
            self.report_ciphertext,
            self.report_hash,
            self.stale_recipient.phone_hash or "",
        ):
            if secret:
                self.assertNotIn(secret, output)

    def test_discovery_finds_every_encrypted_phone_column(self):
        found = {
            (slot.model._meta.label, slot.ciphertext.name, tuple(item.name for item in slot.hashes))
            for slot in encrypted_phone_slots()
        }
        self.assertIn(("alerts.AlertRecipient", "phone_ciphertext", ("phone_hash",)), found)
        self.assertIn(
            ("alerts.Alert", "recipient_phone_ciphertext", ("recipient_phone_hash",)),
            found,
        )
        self.assertIn(
            ("alerts.AlertDelivery", "recipient_phone_ciphertext", ("recipient_phone_hash",)),
            found,
        )
        self.assertIn(
            ("iks.IksReport", "reporter_phone_ciphertext", ("reporter_phone_hash",)),
            found,
        )
        hash_names = {name for _label, _cipher, hashes in found for name in hashes}
        self.assertNotIn("reporter_phone_legacy_sha256", hash_names)

    def test_ciphertext_from_a_different_key_is_detected_and_dry_run_writes_nothing(self):
        recipient_cipher = self.stale_recipient.phone_ciphertext
        report_cipher = self.stale_report.reporter_phone_ciphertext
        report_hash = self.stale_report.reporter_phone_hash
        alert_cipher = self.alert.recipient_phone_ciphertext
        delivery_cipher = self.delivery.recipient_phone_ciphertext
        kept_cipher = self.kept_recipient.phone_ciphertext

        output, errors = self._run()

        self.assertIn("DRY RUN", output)
        self.assertIn("mode=dry-run", output)
        self.assertIn("audit=not-written", output)
        self._assert_no_secrets(output + errors)
        recipient_line = self._line(output, "alerts.AlertRecipient")
        self.assertIn("rows=3", recipient_line)
        self.assertIn("undecryptable=1", recipient_line)
        self.assertIn("action=delete", recipient_line)
        self.assertIn(mask_identifier(self.stale_recipient.pk), recipient_line)
        report_line = self._line(output, "iks.IksReport")
        self.assertIn("undecryptable=1", report_line)
        self.assertIn("action=clear", report_line)
        self.assertIn("undecryptable=1", self._line(output, "alerts.Alert"))
        self.assertIn("undecryptable=1", self._line(output, "alerts.AlertDelivery"))
        self.assertIn("deleted=0", output)
        self.assertIn("cleared=0", output)

        self.stale_recipient.refresh_from_db()
        self.kept_recipient.refresh_from_db()
        self.stale_report.refresh_from_db()
        self.alert.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.stale_recipient.phone_ciphertext, recipient_cipher)
        self.assertEqual(self.kept_recipient.phone_ciphertext, kept_cipher)
        self.assertEqual(self.kept_recipient.phone_number, KEPT_PHONE)
        self.assertEqual(self.stale_report.reporter_phone_ciphertext, report_cipher)
        self.assertEqual(self.stale_report.reporter_phone_hash, report_hash)
        self.assertEqual(self.alert.recipient_phone_ciphertext, alert_cipher)
        self.assertEqual(self.delivery.recipient_phone_ciphertext, delivery_cipher)
        self.assertEqual(AlertRecipient.objects.count(), 3)
        self.assertEqual(IksReport.objects.count(), 2)
        self.assertFalse(AuditLog.objects.filter(action="purge_undecryptable_phones").exists())

    def test_listed_rotation_key_is_not_purged(self):
        previous = Fernet.generate_key().decode()
        with override_settings(PHONE_ENCRYPTION_KEY=previous, PHONE_HASH_KEY="test-hash-secret"):
            token = encrypt_phone("+263776660000")
        rotatable = AlertRecipient.objects.create(name="Rotated", phone_number="+263776660001")
        rotatable.phone_ciphertext = token
        rotatable.save(update_fields=["phone_ciphertext"])

        with override_settings(
            PHONE_ENCRYPTION_KEY=f"test-encryption-secret,{previous}",
            PHONE_HASH_KEY="test-hash-secret",
        ):
            output, _errors = self._run()

        rotatable.refresh_from_db()
        self.assertEqual(rotatable.phone_ciphertext, token)
        self.assertTrue(AlertRecipient.objects.filter(pk=rotatable.pk).exists())
        self.assertNotIn("+263776660000", output)

    def test_apply_deletes_recipient_and_blanks_report_without_deleting_it(self):
        output, errors = self._run("--apply")

        self.assertIn("APPLY", output)
        self.assertIn("mode=apply", output)
        self.assertIn("audit=written", output)
        self._assert_no_secrets(output + errors)
        self.assertFalse(AlertRecipient.objects.filter(pk=self.stale_recipient.pk).exists())
        self.assertTrue(AlertRecipient.objects.filter(pk=self.kept_recipient.pk).exists())
        self.assertTrue(AlertRecipient.objects.filter(pk=self.empty_recipient.pk).exists())
        self.kept_recipient.refresh_from_db()
        self.assertEqual(self.kept_recipient.phone_number, KEPT_PHONE)

        self.assertTrue(IksReport.objects.filter(pk=self.stale_report.pk).exists())
        self.stale_report.refresh_from_db()
        self.kept_report.refresh_from_db()
        self.assertEqual(self.stale_report.reporter_phone_ciphertext, "")
        self.assertEqual(self.stale_report.reporter_phone_hash, "")
        self.assertEqual(self.stale_report.reporter_phone_legacy_sha256, "ab" * 32)
        self.assertEqual(self.stale_report.notes, "River colour changed.")
        self.assertEqual(self.stale_report.indicator_id, self.indicator.pk)
        self.assertEqual(self.kept_report.reporter_phone, KEPT_PHONE)

        self.assertTrue(Alert.objects.filter(pk=self.alert.pk).exists())
        self.assertTrue(AlertDelivery.objects.filter(pk=self.delivery.pk).exists())
        self.alert.refresh_from_db()
        self.delivery.refresh_from_db()
        self.assertEqual(self.alert.recipient_phone_ciphertext, "")
        self.assertEqual(self.alert.recipient_phone_hash, "")
        self.assertEqual(self.alert.message_sent, "Move to higher ground.")
        self.assertEqual(self.delivery.recipient_phone_ciphertext, "")
        self.assertEqual(self.delivery.recipient_phone_hash, "")
        self.assertEqual(self.delivery.message_text, "Move to higher ground.")
        self.assertEqual(self.delivery.alert_id, self.alert.pk)

        entry = AuditLog.objects.get(action="purge_undecryptable_phones")
        self.assertEqual(entry.target_model, "encrypted_phone")
        self.assertEqual(entry.target_id, "batch")
        self.assertIn("deleted=1", entry.detail)
        self.assertIn("cleared=3", entry.detail)
        self.assertNotIn(FOREIGN_PHONE, entry.detail)
        self.assertNotIn(self.stale_ciphertext, entry.detail)
        self.assertNotIn("gAAAA", entry.detail)

        again, _errors = self._run("--apply")
        self.assertIn("undecryptable=0", self._line(again, "alerts.AlertRecipient"))
        self.assertIn("undecryptable=0", self._line(again, "iks.IksReport"))
        self.assertEqual(AuditLog.objects.filter(action="purge_undecryptable_phones").count(), 2)
        self.assertEqual(IksReport.objects.filter(pk=self.stale_report.pk).count(), 1)

    def test_apply_leaves_the_row_when_a_field_cannot_be_blanked(self):
        original = purge_command.blank_value

        def refuse_report_ciphertext(column):
            if column.name == "reporter_phone_ciphertext":
                raise CannotBlank(column.name)
            return original(column)

        with patch.object(purge_command, "blank_value", side_effect=refuse_report_ciphertext):
            output, errors = self._run("--apply")

        self._assert_no_secrets(output + errors)
        self.assertIn("field=reporter_phone_ciphertext cannot be blanked", output)
        self.assertIn("skipped=1", output)
        self.stale_report.refresh_from_db()
        self.assertEqual(self.stale_report.reporter_phone_ciphertext, self.report_ciphertext)
        self.assertEqual(self.stale_report.reporter_phone_hash, self.report_hash)
        self.assertEqual(self.stale_report.notes, "River colour changed.")
        self.assertFalse(AlertRecipient.objects.filter(pk=self.stale_recipient.pk).exists())

    def test_required_field_cannot_be_blanked(self):
        required = models.TextField(null=False, blank=False)
        required.set_attributes_from_name("phone_ciphertext")
        with self.assertRaises(CannotBlank) as raised:
            blank_value(required)
        self.assertEqual(raised.exception.field_name, "phone_ciphertext")

        nullable = models.CharField(max_length=64, null=True, blank=True, unique=True)
        nullable.set_attributes_from_name("phone_hash")
        self.assertIsNone(blank_value(nullable))

        optional = models.TextField(null=False, blank=True)
        optional.set_attributes_from_name("reporter_phone_ciphertext")
        self.assertEqual(blank_value(optional), "")

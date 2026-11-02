"""Remove phone ciphertext that the current keys cannot decrypt.

Production rows encrypted with a lost ``PHONE_ENCRYPTION_KEY`` make
``mask_stored_phone`` log "Stored phone ciphertext could not be decrypted."
on every read. This command finds those rows with ``decrypt_phone`` (the
MultiFernet built from the current ``PHONE_ENCRYPTION_KEY`` list).

Default mode is a dry run: counts per model, masked primary-key ids, and no
writes. ``--apply`` deletes undecryptable ``AlertRecipient`` rows. Every
other model (alerts, deliveries, IKS reports, profiles, audit rows, and any
later phone ciphertext column) keeps the row and clears the ciphertext plus
its HMAC hash when the schema allows an empty or null value. A required
field that cannot be blanked is left untouched and reported.

Phone numbers, ciphertext, and hashes are never written to stdout.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import IntegrityError, models, transaction

from apps.core.phone_crypto import decrypt_phone, redact_phones

_RECIPIENT_LABEL = "alerts.alertrecipient"
_AUDIT_ACTION = "purge_undecryptable_phones"


class CannotBlank(Exception):
    """A column is required, so the row must be left unchanged."""

    def __init__(self, field_name: str):
        self.field_name = field_name
        super().__init__(field_name)


@dataclass(frozen=True)
class PhoneSlot:
    model: type
    ciphertext: models.Field
    hashes: tuple


@dataclass
class ModelResult:
    label: str
    action: str
    rows: int = 0
    undecryptable: int = 0
    deleted: int = 0
    cleared: int = 0
    skipped: int = 0
    masked_ids: list[str] = field(default_factory=list)
    skip_notes: list[str] = field(default_factory=list)


def mask_identifier(pk) -> str:
    """Stable id token that is not the primary key and not a phone number."""
    digest = hashlib.sha256(f"row:{pk}".encode("utf-8")).hexdigest()
    return digest[:8]


def encrypted_phone_slots() -> list[PhoneSlot]:
    """Every concrete column that stores an encrypted phone number."""
    slots: list[PhoneSlot] = []
    for model in apps.get_models():
        if model._meta.proxy or model._meta.abstract:
            continue
        concrete = list(model._meta.concrete_fields)
        by_name = {item.name: item for item in concrete}
        for column in concrete:
            if not _is_phone_ciphertext(column):
                continue
            slots.append(
                PhoneSlot(
                    model=model,
                    ciphertext=column,
                    hashes=_hmac_companions(column.name, by_name),
                )
            )
    slots.sort(key=lambda slot: (slot.model._meta.label_lower, slot.ciphertext.name))
    return slots


def token_is_undecryptable(token) -> bool:
    """True when a stored value is present and MultiFernet cannot read it."""
    if token is None:
        return False
    text = str(token).strip()
    if not text:
        return False
    try:
        decrypt_phone(text)
    except Exception:
        return True
    return False


def blank_value(column: models.Field):
    """Empty or null, matching what the column allows.

    Unique columns use NULL so more than one cleared row does not collide.
    A required column (no NULL, and not a blank string) raises ``CannotBlank``.
    """
    if column.null:
        return None
    if column.unique:
        raise CannotBlank(column.name)
    if column.get_internal_type() in {"CharField", "TextField"} and column.blank:
        return ""
    raise CannotBlank(column.name)


def clear_assignments(slots: list[PhoneSlot]) -> dict:
    assignments = {}
    for slot in slots:
        assignments[slot.ciphertext.name] = blank_value(slot.ciphertext)
        for hash_column in slot.hashes:
            assignments[hash_column.name] = blank_value(hash_column)
    return assignments


def purge_undecryptable_phones(*, apply: bool) -> tuple[list[ModelResult], str]:
    grouped: dict[type, list[PhoneSlot]] = {}
    for slot in encrypted_phone_slots():
        grouped.setdefault(slot.model, []).append(slot)

    results = [
        _purge_model(model, slots, apply=apply)
        for model, slots in grouped.items()
    ]
    audit_note = _write_audit(results) if apply else "audit=not-written"
    return results, audit_note


def render_lines(results: list[ModelResult], *, apply: bool, audit_note: str) -> list[str]:
    if apply:
        lines = ["APPLY — writing changes."]
    else:
        lines = ["DRY RUN — no rows will be changed. Re-run with --apply to clean up."]
    for result in results:
        masked = ",".join(result.masked_ids) if result.masked_ids else "-"
        lines.append(
            f"{result.label}  rows={result.rows}  undecryptable={result.undecryptable}  "
            f"action={result.action}  ids={masked}"
        )
        for note in result.skip_notes:
            lines.append(f"  skipped {note}")
    if not results:
        lines.append("No encrypted phone fields found.")
    lines.append(
        "summary  mode={mode}  models={models}  rows={rows}  undecryptable={bad}  "
        "deleted={deleted}  cleared={cleared}  skipped={skipped}".format(
            mode="apply" if apply else "dry-run",
            models=len(results),
            rows=sum(item.rows for item in results),
            bad=sum(item.undecryptable for item in results),
            deleted=sum(item.deleted for item in results),
            cleared=sum(item.cleared for item in results),
            skipped=sum(item.skipped for item in results),
        )
    )
    lines.append(audit_note)
    return lines


class Command(BaseCommand):
    help = (
        "Report phone ciphertext the current keys cannot decrypt. "
        "Dry-run unless --apply is passed. Never prints phone numbers."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help=(
                "Delete undecryptable alert recipients and blank undecryptable "
                "phone ciphertext and HMAC hashes on every other model."
            ),
        )

    def handle(self, *args, **options):
        apply = bool(options["apply"])
        results, audit_note = purge_undecryptable_phones(apply=apply)
        for line in render_lines(results, apply=apply, audit_note=audit_note):
            self.stdout.write(redact_phones(line))


def _is_phone_ciphertext(column: models.Field) -> bool:
    if not isinstance(column, (models.CharField, models.TextField)):
        return False
    return column.name.endswith("_ciphertext") and "phone" in column.name


def _hmac_companions(ciphertext_name: str, by_name: dict) -> tuple:
    prefix = ciphertext_name[: -len("_ciphertext")]
    companion = by_name.get(f"{prefix}_hash")
    if isinstance(companion, (models.CharField, models.TextField)):
        return (companion,)
    return ()


def _purge_model(model, slots: list[PhoneSlot], *, apply: bool) -> ModelResult:
    action = "delete" if model._meta.label_lower == _RECIPIENT_LABEL else "clear"
    result = ModelResult(label=model._meta.label, action=action)
    with transaction.atomic():
        pending: list[tuple] = []
        for instance in model._default_manager.all().order_by("pk").iterator(chunk_size=200):
            result.rows += 1
            failed = [
                slot
                for slot in slots
                if token_is_undecryptable(getattr(instance, slot.ciphertext.attname))
            ]
            if failed:
                pending.append((instance.pk, failed))
        result.undecryptable = len(pending)
        result.masked_ids = [mask_identifier(pk) for pk, _failed in pending]
        if apply:
            _apply_pending(model, action, pending, result)
        else:
            transaction.set_rollback(True)
    return result


def _apply_pending(model, action: str, pending: list[tuple], result: ModelResult) -> None:
    for pk, failed in pending:
        masked = mask_identifier(pk)
        if action == "delete":
            with transaction.atomic():
                model._default_manager.filter(pk=pk).delete()
            result.deleted += 1
            continue
        try:
            assignments = clear_assignments(failed)
        except CannotBlank as exc:
            result.skipped += 1
            result.skip_notes.append(
                f"id={masked} field={exc.field_name} cannot be blanked; row left unchanged"
            )
            continue
        try:
            with transaction.atomic():
                updated = model._default_manager.filter(pk=pk).update(**assignments)
        except IntegrityError:
            result.skipped += 1
            result.skip_notes.append(
                f"id={masked} could not be blanked; row left unchanged"
            )
            continue
        if updated:
            result.cleared += 1
        else:
            result.skipped += 1
            result.skip_notes.append(
                f"id={masked} row was already gone; left unchanged"
            )


def _write_audit(results: list[ModelResult]) -> str:
    audit_model = _audit_model()
    if audit_model is None:
        return "audit=skipped model does not fit"
    deleted = sum(item.deleted for item in results)
    cleared = sum(item.cleared for item in results)
    skipped = sum(item.skipped for item in results)
    undecryptable = sum(item.undecryptable for item in results)
    detail = (
        f"deleted={deleted} cleared={cleared} skipped={skipped} "
        f"undecryptable={undecryptable}"
    )
    detail_field = audit_model._meta.get_field("detail")
    if detail_field.max_length:
        detail = detail[: detail_field.max_length]
    with transaction.atomic():
        entry = audit_model.objects.create(
            actor=None,
            actor_label="purge_undecryptable_phones",
            action=_AUDIT_ACTION,
            target_model="encrypted_phone",
            target_id="batch",
            detail=detail,
        )
    return f"audit=written id={mask_identifier(entry.pk)}"


def _audit_model():
    try:
        from apps.core.models import AuditLog
    except Exception:
        return None
    try:
        names = {column.name for column in AuditLog._meta.concrete_fields}
    except Exception:
        return None
    required = {"action", "target_model", "target_id", "detail"}
    if not required.issubset(names):
        return None
    action = AuditLog._meta.get_field("action")
    if action.max_length is not None and action.max_length < len(_AUDIT_ACTION):
        return None
    target_model = AuditLog._meta.get_field("target_model")
    if target_model.max_length is not None and target_model.max_length < len("encrypted_phone"):
        return None
    target_id = AuditLog._meta.get_field("target_id")
    if target_id.max_length is not None and target_id.max_length < len("batch"):
        return None
    return AuditLog

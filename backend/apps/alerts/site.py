"""Chadereka Ward 1 is the only project site.

A blank ward on a real station, a new real station, or an unassigned
recipient or report means this site. It does not mean every ward. An
explicit other ward stays other. A simulated station is never given the
live recipient list. An unrecognised stored value is left unchanged and
is reported as a conflict.
"""

from apps.alerts.registration import WARD_1, WARD_OTHER, match_ward

PROJECT_WARD = WARD_1
PROJECT_LABEL = "Chadereka Ward 1"


def classify_stored_ward(raw: str) -> str:
    """Return project, other, blank, or conflict."""

    text = (raw or "").strip()
    if not text:
        return "blank"
    matched = match_ward(text)
    if matched == PROJECT_WARD:
        return "project"
    if matched == WARD_OTHER:
        return "other"
    return "conflict"


def effective_real_ward(raw: str) -> tuple[str, str]:
    """Ward used for a real station, and a block reason when nobody is messaged."""

    kind = classify_stored_ward(raw)
    if kind in ("blank", "project"):
        return PROJECT_WARD, ""
    if kind == "other":
        return WARD_OTHER, ""
    return "", (
        f"This station is stored as {raw!r}, which is not {PROJECT_LABEL}. "
        "That value was not changed, and nobody was messaged."
    )


def apply_project_site_backfill(node_model, recipient_model, report_model) -> dict:
    """Assign the project site only where the stored ward is blank or an alias.

    Safe to run more than once. Does not change a simulated station, an
    explicit other ward, or an unrecognised value. The reverse is not an
    automatic undo: a ward that was already Chadereka Ward 1 cannot be
    told apart from one this function filled in.
    """

    report = {
        "nodes_assigned": [],
        "recipients_assigned": [],
        "reports_assigned": [],
        "simulated_left": [],
        "other_left": [],
        "conflicts": [],
    }
    for node in node_model.objects.all().order_by("device_id"):
        if node.is_simulated:
            report["simulated_left"].append(node.device_id)
            continue
        _assign(node, "device_id", "nodes_assigned", report)
    for recipient in recipient_model.objects.all().order_by("pk"):
        _assign(recipient, "pk", "recipients_assigned", report)
    for row in report_model.objects.all().order_by("pk"):
        _assign(row, "pk", "reports_assigned", report)
    return report


def _assign(row, identity: str, bucket: str, report: dict) -> None:
    kind = classify_stored_ward(getattr(row, "ward", ""))
    label = getattr(row, identity)
    if kind == "other":
        report["other_left"].append(label)
        return
    if kind == "conflict":
        report["conflicts"].append({"record": label, "ward": row.ward})
        return
    if kind == "project" and (row.ward or "") == PROJECT_WARD:
        return
    row.ward = PROJECT_WARD
    row.save(update_fields=["ward"])
    report[bucket].append(label)

"""Query helpers for dashboard history windows."""

from django.db.models import F, Window
from django.db.models.functions import RowNumber

MAX_POINTS_MIN = 10
MAX_POINTS_MAX = 1000


def parse_max_points(raw):
    """Return ``(points, error)``.

    Missing means no thinning. Anything that is not an integer from 10 to
    1000 is rejected so a typo cannot silently return the wrong series.
    """

    if raw is None:
        return None, None
    text = str(raw).strip()
    if text == "":
        return None, None
    if not text.lstrip("-").isdigit():
        return None, "Enter an integer from 10 to 1000."
    value = int(text)
    if value < MAX_POINTS_MIN or value > MAX_POINTS_MAX:
        return None, "Enter an integer from 10 to 1000."
    return value, None


def thin_readings(queryset, max_points):
    """Keep at most ``max_points`` rows spread across the current filter.

    The first and last rows are always kept. Row numbers come from a window
    so the database does the selection instead of loading every sample.
    """

    total = queryset.count()
    ordered = queryset.order_by("-recorded_at", "-pk")
    if total <= max_points:
        return ordered

    step = (total - 1) / (max_points - 1)
    rows = {1, total}
    for index in range(max_points):
        rows.add(int(round(index * step)) + 1)

    numbered = queryset.annotate(
        rn=Window(
            expression=RowNumber(),
            order_by=[F("recorded_at").asc(), F("pk").asc()],
        )
    )
    return numbered.filter(rn__in=sorted(rows)).order_by("-recorded_at", "-pk")

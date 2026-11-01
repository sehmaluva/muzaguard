"""QuerySet lookups that match a phone argument by keyed hash, not plaintext."""

from django.db import models


class PhoneLookupQuerySet(models.QuerySet):
    phone_lookups: dict[str, str] = {}

    def _rewrite(self, kwargs):
        from apps.core.phone_crypto import hash_phone

        rewritten = dict(kwargs)
        for source, target in self.phone_lookups.items():
            if source in rewritten:
                raw = rewritten.pop(source)
                rewritten[target] = hash_phone(raw) if raw else ""
        return rewritten

    def filter(self, *args, **kwargs):
        return super().filter(*args, **self._rewrite(kwargs))

    def exclude(self, *args, **kwargs):
        return super().exclude(*args, **self._rewrite(kwargs))

    def get(self, *args, **kwargs):
        return super().get(*args, **self._rewrite(kwargs))


def phone_lookup_manager(mapping: dict[str, str]):
    class _QuerySet(PhoneLookupQuerySet):
        phone_lookups = dict(mapping)

    return _QuerySet.as_manager()

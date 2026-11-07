import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class AlertsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.alerts"

    def ready(self):
        from celery.signals import worker_ready

        def _repair_attention(sender=None, **kwargs):
            from apps.alerts.attention import rearm_due_attention

            try:
                rearm_due_attention()
            except Exception:
                logger.exception("Could not repair coordinator attention after worker start")

        # One scan when a worker process starts. Not a repeating database poll.
        worker_ready.connect(_repair_attention, dispatch_uid="muzaguard-rearm-attention")

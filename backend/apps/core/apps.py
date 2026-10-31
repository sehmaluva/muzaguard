from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"

    def ready(self):
        import apps.core.signals  # noqa: F401
        from apps.core.phone_crypto import install_phone_log_redaction, warn_if_dev_phone_keys

        install_phone_log_redaction()
        warn_if_dev_phone_keys()

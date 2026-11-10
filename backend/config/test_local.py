"""Local-only disposable PostGIS test database; never connects to Render."""
import getpass
from .settings import *  # noqa: F403
DATABASES = {"default": {"ENGINE": "django.contrib.gis.db.backends.postgis", "NAME": "muzaguard_iks_local_only", "HOST": "/var/run/postgresql", "USER": getpass.getuser(), "PASSWORD": "", "CONN_MAX_AGE": 600, "CONN_HEALTH_CHECKS": True, "TEST": {"NAME":"test_muzaguard_iks_menus"}}}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SMS_USE_MOCK = True
WHATSAPP_ACCESS_TOKEN = ""
WHATSAPP_PHONE_NUMBER_ID = ""
CELERY_TASK_ALWAYS_EAGER = False

# Disable all live outbound credentials in the test settings (values never read here).
TWILIO_ACCOUNT_SID = ""
TWILIO_AUTH_TOKEN = ""
AFRICASTALKING_API_KEY = ""
AFRICASTALKING_USERNAME = "sandbox"
SMS_PROVIDER = "africastalking"

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
SECURE_SSL_REDIRECT = False

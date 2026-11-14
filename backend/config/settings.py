"""
Django settings for the MuzaGuard backend.

Configuration is intentionally lean: it wires up GeoDjango (PostGIS), Django
REST Framework, JWT dashboard authentication (``core``), and CORS, and
registers the placeholder domain apps- which still implement no models, APIs,
or business logic of their own.

The database is configured entirely from the ``DATABASE_URL`` environment
variable (parsed by ``dj-database-url``), so the same codebase can point at a
local PostGIS instance or a Neon-hosted PostGIS instance simply by swapping the
active ``.env`` file. See ``backend/README.md``.
"""

from datetime import timedelta
from pathlib import Path
import sys

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
import os

# ---------------------------------------------------------------------------
# Paths & environment
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent

# Load a local .env file if present (never committed). Component-level env
# files live at backend/.env- see .env.local.example / .env.neon.example.
load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "insecure-dev-key-change-me")

MUZAGUARD_DEVICE_API_KEY = os.environ.get("MUZAGUARD_DEVICE_API_KEY", "")

# Fail closed: production stays off unless DJANGO_DEBUG is set explicitly.
# Local examples and docker-compose set DJANGO_DEBUG=True.
DEBUG = env_bool("DJANGO_DEBUG", False)

# Django's test runner forces DEBUG=False. Phone helpers still need a key then.
TESTING = "test" in sys.argv

ALLOWED_HOSTS = env_list(
    "DJANGO_ALLOWED_HOSTS",
    "localhost,127.0.0.1,testserver,backend,nginx,frontend,.onrender.com,.ngrok-free.app,.ngrok-free.dev,.ngrok.io,.ngrok.app",
)
# Django's test client sends Host: testserver. Keep that host allowed when
# DJANGO_ALLOWED_HOSTS overrides the default, without opening every host.
if "testserver" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("testserver")

CSRF_TRUSTED_ORIGINS = env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "http://localhost,http://localhost:80,http://localhost:5173,http://localhost:8000,https://*.onrender.com,https://*.ngrok-free.app,https://*.ngrok-free.dev,https://*.ngrok.io,https://*.ngrok.app",
)

# Trust reverse proxy SSL termination (ngrok, Nginx, Render load balancer).
# Harmless in local dev: without X-Forwarded-Proto: https the request stays HTTP.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

# HTTPS-only cookies, HSTS, and SSL redirect when DEBUG is false.
# Kept as a small applied dict so local runserver (DEBUG=true) is unchanged.
from apps.core.http_security import production_https_settings

globals().update(production_https_settings(DEBUG))

JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY") or SECRET_KEY


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # GeoDjango- required for PostGIS spatial fields & queries.
    "django.contrib.gis",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
]

# Placeholder domain apps (no functionality implemented yet).
LOCAL_APPS = [
    "apps.core",
    "apps.sensors",
    "apps.monitoring",
    "apps.forecasting",
    "apps.uncertainty",
    "apps.alerts",
    "apps.iks",
    "apps.rescue",
    "apps.simulation",
    "apps.analytics",
]

# Daphne must be listed before django.contrib.staticfiles so runserver and
# the production process share one ASGI application (HTTP + WebSocket).
INSTALLED_APPS = ["daphne", "channels"] + DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
]

try:
    import whitenoise  # noqa: F401

    MIDDLEWARE.append("whitenoise.middleware.WhiteNoiseMiddleware")
except ImportError:
    pass

MIDDLEWARE.extend(
    [
        "django.contrib.sessions.middleware.SessionMiddleware",
        "django.middleware.common.CommonMiddleware",
        "django.middleware.csrf.CsrfViewMiddleware",
        "django.contrib.auth.middleware.AuthenticationMiddleware",
        "django.contrib.messages.middleware.MessageMiddleware",
        "django.middleware.clickjacking.XFrameOptionsMiddleware",
        "apps.core.api_errors.ApiJsonErrorMiddleware",
    ]
)

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


# ---------------------------------------------------------------------------
# Database (GeoDjango / PostGIS)
# ---------------------------------------------------------------------------
# Parsed from DATABASE_URL. We force the PostGIS backend so spatial features
# are always available regardless of whether the URL scheme is postgres:// or
# postgis://. A local default is provided so management commands that don't hit
# the DB (e.g. `check`) work without a .env file.
DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL",
        default="postgis://muzaguard:muzaguard@localhost:5432/muzaguard",
        conn_max_age=600,
        # Neon drops idle sockets. Check a pooled connection before reuse so
        # the first request after wake opens a fresh one instead of failing.
        conn_health_checks=True,
        engine="django.contrib.gis.db.backends.postgis",
    )
}


# ---------------------------------------------------------------------------
# Password validation
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

try:
    import whitenoise  # noqa: F401

    STATIC_STORAGE_BACKEND = "whitenoise.storage.CompressedStaticFilesStorage"
except ImportError:
    STATIC_STORAGE_BACKEND = "django.contrib.staticfiles.storage.StaticFilesStorage"

# Django's default file storage. IKS photos and voice notes do not use this
# directory: they are stored in the database (IksMedia.data) because the
# Render disk is ephemeral and would drop files on the next deploy.
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
# Optional cap for one WhatsApp photo or voice note. Default 10 MB.
IKS_MEDIA_MAX_BYTES = int(os.environ.get("IKS_MEDIA_MAX_BYTES", str(10 * 1024 * 1024)))

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": STATIC_STORAGE_BACKEND,
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# Django REST Framework (minimal- expanded in later steps)
# ---------------------------------------------------------------------------
# POST /api/sensors/readings/ has no throttle. One post every 2 seconds from
# a single demo device is accepted. Render's free web service sleeps after
# about 15 minutes without traffic and runs on a small instance; it does not
# apply its own per-request cap at that rate. A 2-second interval is about
# 30 rows a minute. Use it for the live demo, not as an overnight setting.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=int(os.environ.get("JWT_ACCESS_TOKEN_MINUTES", "300"))
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=int(os.environ.get("JWT_REFRESH_TOKEN_DAYS", "7"))
    ),
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
# Browser clients must be listed explicitly. The ESP32 node, Africa's Talking
# USSD/SMS callbacks, and WhatsApp webhooks are server-to-server and do not
# send an Origin header, so this list does not apply to them.
#
# DJANGO_CORS_ALLOWED_ORIGINS is a comma-separated list of origins (scheme,
# host, and port; no path). The default covers the Vite dev server and the
# docker-compose nginx / frontend ports. Set the deployed dashboard origin
# in production (see render.yaml).
from corsheaders.defaults import default_headers

_LOCAL_DASHBOARD_ORIGINS = ",".join(
    [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:80",
        "http://127.0.0.1:80",
    ]
)
CORS_ALLOWED_ORIGINS = env_list(
    "DJANGO_CORS_ALLOWED_ORIGINS",
    _LOCAL_DASHBOARD_ORIGINS,
)
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_HEADERS = list(default_headers) + [
    "x-device-api-key",
]
# The previous onrender.com and ngrok wildcards matched every site on those
# platforms, so they are not used. While DEBUG is on, any localhost or
# 127.0.0.1 port is also accepted so the Vite dev server can change ports.
CORS_ALLOWED_ORIGIN_REGEXES = (
    [
        r"^http://localhost(:\d+)?$",
        r"^http://127\.0\.0\.1(:\d+)?$",
    ]
    if DEBUG
    else []
)

# Operational decision: rate of rise over a time window, then optional IKS
# corroboration. Tests and deployments override these without a schema change.
# FORECASTING_CONFIDENCE_THRESHOLD, FORECASTING_MIN_READINGS, and
# FORECASTING_MAX_READINGS are no longer used to choose a model. They remain
# so older environment files do not break.
FORECASTING_CONFIDENCE_THRESHOLD = float(
    os.environ.get("FORECASTING_CONFIDENCE_THRESHOLD", "0.6")
)
# Expected spacing of a healthy node. Default matches the firmware send
# interval (15 minutes). A gap is unexpected only when it exceeds this value
# times FORECASTING_GAP_TOLERANCE. The check does not assume 5-minute samples.
# Set this to 60 if the node reports hourly, so a normal hourly gap is not flagged.
FORECASTING_EXPECTED_INTERVAL_MINUTES = float(
    os.environ.get("FORECASTING_EXPECTED_INTERVAL_MINUTES", "15")
)
FORECASTING_GAP_TOLERANCE = float(os.environ.get("FORECASTING_GAP_TOLERANCE", "1.5"))
FORECASTING_RECENT_WINDOW_MINUTES = float(
    os.environ.get("FORECASTING_RECENT_WINDOW_MINUTES", "30")
)
FORECASTING_MIN_READINGS = int(os.environ.get("FORECASTING_MIN_READINGS", "3"))
FORECASTING_MAX_READINGS = int(os.environ.get("FORECASTING_MAX_READINGS", "30"))
# Look-back for the rate-of-rise rule, in minutes, not a count of packets.
# 60 minutes covers a 15-minute node with several samples and an on-time
# hourly pair. If hourly packets can arrive late, set this to 120.
FORECASTING_RATE_WINDOW_MINUTES = float(
    os.environ.get("FORECASTING_RATE_WINDOW_MINUTES", "60")
)
# 0.2 cm/min is 12 cm/hour. 0.5 cm/min is 30 cm/hour.
FORECASTING_RATE_MODERATE_CM_PER_MIN = float(
    os.environ.get("FORECASTING_RATE_MODERATE_CM_PER_MIN", "0.2")
)
FORECASTING_RATE_HIGH_CM_PER_MIN = float(
    os.environ.get("FORECASTING_RATE_HIGH_CM_PER_MIN", "0.5")
)
# Map contact state only. A node is stale when its newest reading is older
# than this. It does not change the 60-minute rate-of-rise rule, and a stale
# or unknown rate is not reported as normal. Default is three 15-minute posts.
NODE_READING_STALE_MINUTES = float(os.environ.get("NODE_READING_STALE_MINUTES", "45"))
# A fix older than this is kept and shown as last-known, not as a live fix.
GPS_FIX_MAX_AGE_SECONDS = float(os.environ.get("GPS_FIX_MAX_AGE_SECONDS", "180"))

# Phone numbers at rest. Do not commit real values.
# PHONE_ENCRYPTION_KEY may be a Fernet key or any long secret (a Fernet key is
# derived when the value is not already one). Comma-separate keys to rotate:
# the first key encrypts new values and every listed key can decrypt.
# PHONE_HASH_KEY is the HMAC secret for lookup hashes. Use a different secret.
PHONE_ENCRYPTION_KEY = os.environ.get("PHONE_ENCRYPTION_KEY", "")
PHONE_HASH_KEY = os.environ.get("PHONE_HASH_KEY", "")

SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "africastalking").strip().lower()
# Minutes before the same alert level is sent again. A higher level is not held.
ALERT_COOLDOWN_MINUTES = float(os.environ.get("ALERT_COOLDOWN_MINUTES", "30"))
# Optional voice-note transcription. Empty means keyword matching only.
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
IKS_STT_MODEL = os.environ.get("IKS_STT_MODEL", "whisper-1").strip() or "whisper-1"
AFRICASTALKING_USERNAME = os.environ.get("AFRICASTALKING_USERNAME", "").strip()
AFRICASTALKING_API_KEY = os.environ.get("AFRICASTALKING_API_KEY", "").strip()
AFRICASTALKING_SENDER_ID = os.environ.get("AFRICASTALKING_SENDER_ID")
# Twilio is the primary public SMS path when these are set. Leave them blank
# to keep Africa's Talking as the only provider. A trial account can text
# only numbers you have verified in Twilio.
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
TWILIO_MESSAGING_SERVICE_SID = os.environ.get(
    "TWILIO_MESSAGING_SERVICE_SID", ""
).strip()
ALERTS_ESCALATION_MINUTES = float(os.environ.get("ALERTS_ESCALATION_MINUTES", "15"))
# Demo only. Not a validated duty-roster policy. One Celery countdown per
# pending warning; the worker does not poll the database on a timer.
COORDINATOR_ATTENTION_MINUTES = float(
    os.environ.get("COORDINATOR_ATTENTION_MINUTES", "15")
)

# Chadereka Ward 1, near the Hoya and Musengezi confluence, used when a
# report does not carry its own coordinates.
IKS_DEFAULT_LAT = float(os.environ.get("IKS_DEFAULT_LAT", "-16.40"))
IKS_DEFAULT_LNG = float(os.environ.get("IKS_DEFAULT_LNG", "31.05"))
# Reports in this window are counted as support beside the sensor risk.
# They do not change that risk. MIN_REPORTS is unused and kept so an old
# environment variable does not crash a deploy. Confidence still decides
# whether a classified report qualifies for the count.
IKS_CORROBORATION_HOURS = float(os.environ.get("IKS_CORROBORATION_HOURS", "12"))
IKS_CORROBORATION_MIN_REPORTS = int(
    os.environ.get("IKS_CORROBORATION_MIN_REPORTS", "2")
)
IKS_CORROBORATION_MIN_CONFIDENCE = int(
    os.environ.get("IKS_CORROBORATION_MIN_CONFIDENCE", "3")
)
# Handshake token for the webhook GET. The view falls back to "muzaguard-dev"
# only when this is empty and DEBUG is true. Production must set it.
WHATSAPP_VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "").strip()
# Meta app secret. The webhook checks X-Hub-Signature-256 (HMAC-SHA256 of the
# raw body) against this. Empty and DEBUG is false rejects every post.
WHATSAPP_APP_SECRET = os.environ.get("WHATSAPP_APP_SECRET", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_ACCESS_TOKEN = os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip()
WHATSAPP_BUSINESS_ACCOUNT_ID = os.environ.get(
    "WHATSAPP_BUSINESS_ACCOUNT_ID", ""
).strip()
WHATSAPP_API_VERSION = os.environ.get("WHATSAPP_API_VERSION", "v26.0").strip()
USSD_SERVICE_CODE = os.environ.get("USSD_SERVICE_CODE", "*384#").strip()


# ---------------------------------------------------------------------------
# GeoDjango- GDAL / GEOS libraries
# ---------------------------------------------------------------------------
# GeoDjango locates libgdal / libgeos_c automatically via ctypes in most
# environments. If auto-detection fails, set explicit paths here (or via the
# GDAL_LIBRARY_PATH / GEOS_LIBRARY_PATH environment variables), e.g.:
# GDAL_LIBRARY_PATH = os.environ.get("GDAL_LIBRARY_PATH")
# GEOS_LIBRARY_PATH = os.environ.get("GEOS_LIBRARY_PATH")
if os.environ.get("GDAL_LIBRARY_PATH"):
    GDAL_LIBRARY_PATH = os.environ["GDAL_LIBRARY_PATH"]
if os.environ.get("GEOS_LIBRARY_PATH"):
    GEOS_LIBRARY_PATH = os.environ["GEOS_LIBRARY_PATH"]


# ---------------------------------------------------------------------------
# Celery Asynchronous Task Queue & Broker
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = os.environ.get(
    "CELERY_BROKER_URL",
    os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
)
CELERY_RESULT_BACKEND = os.environ.get(
    "CELERY_RESULT_BACKEND", "redis://localhost:6379/0"
)
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 15 * 60  # 15 minutes
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_ALWAYS_EAGER", False)
CELERY_TASK_EAGER_PROPAGATES = True

# Live dashboard fan-out. REDIS_URL selects Redis in deployed environments.
# Tests and machines without Redis use the in-process layer so HTTP ingest
# still succeeds and WebSocket tests do not need a broker.
_REDIS_URL = os.environ.get("REDIS_URL", "").strip()
if TESTING or not _REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {"BACKEND": "channels.layers.InMemoryChannelLayer"},
    }
else:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [
                    {
                        "address": _REDIS_URL,
                        # Channels blocks for 5s waiting for messages. redis-py
                        # 8 defaults to a 5s read timeout, racing that response
                        # and disconnecting idle WebSockets. Allow headroom.
                        "socket_timeout": 10,
                        "socket_connect_timeout": 5,
                    }
                ]
            },
        }
    }

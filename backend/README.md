# MuzaGuard backend

Django 5.2 and Django REST Framework. The flood decision, community reports, registration, and outbound warnings all live here. There is no trained model in this service.

PostgreSQL is used with the PostGIS extension because a report can store a coordinate. The service does not load satellite imagery or draw a flood map.

## Run locally

GeoDjango needs the GDAL and GEOS libraries installed on the machine (`gdal-bin`, `libgdal-dev`, `libgeos-dev` on Debian or Ubuntu).

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

`DATABASE_URL` selects the database. `backend/.env.local.example` uses a local Postgres socket (`postgis:///muzaguard`). `backend/.env.neon.example` is a Neon URL and must keep `sslmode=require`. From the repository root, `docker compose up -d postgis redis` publishes PostGIS on host port **5433** and Redis on **6380**. Point `DATABASE_URL` and `REDIS_URL` at those ports if you use Compose. Enable PostGIS once per database:

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
```

`python manage.py create_demo_users` creates `admin`, `rescue`, and `viewer`. Set `ADMIN_PASSWORD`, `RESCUE_PASSWORD`, and `VIEWER_PASSWORD` yourself. The command prints a new password when it creates the account. Do not reuse a demo password on Render.

## Dashboard accounts

JWT access and refresh tokens.

- `POST /api/auth/login/` with `username` and `password` returns `access` and `refresh`.
- `POST /api/auth/refresh/` returns a new access token.
- `POST /api/auth/logout/` blacklists the refresh token.
- `GET /api/auth/me/` returns the user and role.

Roles on `core.Profile`:

- `admin`: recipient directory, phone changes, staff users, escalation check.
- `rescue_coordinator`: approve or reject a warning, file a focal-person report. No recipient directory.
- `viewer`: read sensors, the decision, alerts, and reports, including the unread count.

Access tokens last 30 minutes and refresh tokens 7 days unless `JWT_ACCESS_TOKEN_MINUTES` is set. Set `JWT_SIGNING_KEY` in any shared deployment.

## Phone numbers

`PHONE_ENCRYPTION_KEY` encrypts the number (Fernet, or any long secret; a key is derived if it is not already Fernet). `PHONE_HASH_KEY` is the HMAC used to find a number. Both are required when `DJANGO_DEBUG=false`. With debug on, a blank pair is derived from `DJANGO_SECRET_KEY` and must not be used for real recipients.

The web service and the Celery worker must use the same two values. Do not change them after a number has been stored. A different encryption key cannot decrypt the row. A different hash key will not match inbound SMS, USSD, or WhatsApp to that person. Encryption can be rotated by putting the new secret first and keeping every older secret, comma-separated. The hash key cannot be rotated that way.

The API returns a mask to admins, for example `+263 77 *** **89`. Other roles do not receive the number. Changing a number is `POST /api/alerts/recipients/<id>/phone/` and is admin-only. The general recipient update refuses a phone field.

## River decision

`backend/apps/forecasting/fallback.py` computes centimetres per minute over `FORECASTING_RATE_WINDOW_MINUTES` (default 60). Thresholds default to 0.2 and 0.5 cm/min: normal, moderate, high. A flat or falling river is normal. One reading is unknown.

`backend/apps/forecasting/decision.py` keeps that sensor level. Distinct registered reporters are counted beside it and do not change it. A positive rate with a wet rain plate in the same window is labelled "Local rainfall likely contributing". A positive rate with no local rain is labelled "Possible upstream inflow or dam release, check upstream reports". That label is indicative only.

Public SMS uses Twilio as the primary provider when `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` or `TWILIO_MESSAGING_SERVICE_SID` are set. Africa's Talking can be turned on as a second send of the same approved warning. A Twilio trial account can text only verified numbers. The dashboard toggle is `GET` and `PATCH /api/alerts/sms-channels/`.

These environment variables override the defaults. They are optional:

- `FORECASTING_RATE_WINDOW_MINUTES` (60)
- `FORECASTING_RATE_MODERATE_CM_PER_MIN` (0.2)
- `FORECASTING_RATE_HIGH_CM_PER_MIN` (0.5)
- `FORECASTING_EXPECTED_INTERVAL_MINUTES` (15) and `FORECASTING_GAP_TOLERANCE` (1.5), a sampling note only; they do not change the level
- `IKS_CORROBORATION_HOURS` (12)
- `IKS_CORROBORATION_MIN_REPORTS` is unused. Reporter support is a count, not a gate. The variable remains so older environments still start.
- `IKS_CORROBORATION_MIN_CONFIDENCE` (3)

```text
GET /api/forecasting/assessment/<device_id>/
GET /api/forecasting/review/<device_id>/
GET /api/forecasting/assessments/?device_id=<device_id>
GET /api/iks/corroboration/
```

A moderate or high result queues one pending alert. Another reading during that rise does not queue a second alert. The next rise can queue after a later assessment is normal. Sending happens only in `POST /api/alerts/<id>/approve/`.

## Community reports

`backend/apps/iks/keywords.py` is the whole matcher: a phrase list, whole-word comparison, English and Shona. Free text with no number is stored at confidence 3. `river_muddy 4` still requires a confidence from 1 to 5.

WhatsApp photos and voice notes are downloaded with `WHATSAPP_ACCESS_TOKEN` and stored on `IksMedia` in Postgres, not on disk. `IKS_MEDIA_MAX_BYTES` defaults to 10485760 (10 MB). Document and video messages are refused.

```text
GET  /api/iks/indicators/                 viewer or above
GET  /api/iks/reports/                    viewer or above
POST /api/iks/reports/                    rescue coordinator or admin
GET  /api/iks/reports/unread-count/       viewer or above
POST /api/iks/reports/<id>/read/          viewer or above
GET  /api/iks/reports/<id>/media/<id>/    viewer or above
POST /api/iks/ussd/                       public Africa's Talking callback
GET  /api/iks/whatsapp/                   Meta webhook verification
POST /api/iks/whatsapp/                   Meta inbound messages
POST /api/alerts/sms/incoming/            public SMS callback
```

## Registration and broadcasts

Questions, in order: language, name (2–60 characters), ward, village (2–60), self-declared role, privacy consent (press 1). Ward and role choices are `WARDS` and `COMMUNITY_ROLES` in `backend/apps/alerts/registration.py`. The notice text is `backend/apps/core/onboarding.py`.

`community_role` is not the dashboard role and it is not the routing role (`primary`, `secondary`, `community`) used for escalation. A self-declared ward coordinator stays a community recipient unless an admin sets the routing role.

USSD keeps the answers in the accumulated `*` string and writes the row only after consent. WhatsApp stores `registration_step` on the recipient. SMS accepts one comma-separated `REG` or `NYORESA` message and treats that send as consent. `stop` and `kanzura` set `is_active` false.

`approve_alert` sends only to rows with `registration_status=complete` and `is_active=true`. The queued recipient count uses the same filter. Each person receives their language on their chosen channel (SMS, WhatsApp, or both).

People already in the database, and people an admin adds on the dashboard, are complete. Migration `0009_recipient_registration` marks existing rows complete.

```text
GET/POST        /api/alerts/recipients/                 admin
GET/PATCH/DELETE /api/alerts/recipients/<id>/          admin
POST            /api/alerts/recipients/<id>/phone/      admin
GET             /api/alerts/                            viewer or above
POST            /api/alerts/<id>/approve/               rescue coordinator or admin
POST            /api/alerts/<id>/reject/                rescue coordinator or admin
POST            /api/alerts/<id>/acknowledge/           rescue coordinator or admin
POST            /api/alerts/escalate-check/             admin
POST            /api/sensors/readings/                  header X-Device-API-Key
```

Unacknowledged sent alerts older than `ALERTS_ESCALATION_MINUTES` (default 15) are escalated to active, complete secondary recipients.

## Sensors

`POST /api/sensors/readings/` checks `X-Device-API-Key` against `MUZAGUARD_DEVICE_API_KEY`. The decision reads `water_level_cm` and `recorded_at`. If `recorded_at` is omitted, the server time is stored. Listing readings requires a viewer or above.

## Environment variables

From `backend/.env.example`, the root `.env.example`, and `render.yaml`. Use placeholders. Do not commit real values.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostGIS URL. Neon URLs need `sslmode=require`. |
| `DJANGO_SECRET_KEY` | Django secret. |
| `DJANGO_DEBUG` | `false` in production. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hosts. |
| `DJANGO_CORS_ALLOWED_ORIGINS` | Dashboard origin, for example `https://muzaguard-frontend.onrender.com`. |
| `JWT_SIGNING_KEY` | Separate from the Django secret. |
| `PHONE_ENCRYPTION_KEY` | Fernet (or a long secret). Same value on the worker. Do not change after data exists. |
| `PHONE_HASH_KEY` | Different secret from the encryption key. Same value on the worker. Do not change after data exists. |
| `MUZAGUARD_DEVICE_API_KEY` | ESP32 `X-Device-API-Key`. |
| `SMS_PROVIDER` | `africastalking` or leave credentials blank to use the mock client. |
| `AFRICASTALKING_USERNAME` | `sandbox` for the sandbox. |
| `AFRICASTALKING_API_KEY` | Africa's Talking key. |
| `AFRICASTALKING_SENDER_ID` | Optional. Empty in the sandbox. |
| `USSD_SERVICE_CODE` | Default `*384#`. |
| `ALERTS_ESCALATION_MINUTES` | Default 15. |
| `WHATSAPP_ACCESS_TOKEN` | Graph API token. Also used to download media. |
| `WHATSAPP_PHONE_NUMBER_ID` | Sender phone-number id. |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | WABA id, used for the one-time subscription call below. |
| `WHATSAPP_API_VERSION` | Default `v21.0`. |
| `WHATSAPP_VERIFY_TOKEN` | Must match the token typed in the Meta webhook form. |
| `WHATSAPP_APP_SECRET` | Checks `X-Hub-Signature-256`. Required when debug is false. |
| `IKS_MEDIA_MAX_BYTES` | Optional. Default 10485760. |
| `REDIS_URL` | Redis. |
| `CELERY_BROKER_URL` | Usually the same Redis URL. |
| `CELERY_RESULT_BACKEND` | Usually the same Redis URL. |

Frontend: `VITE_API_BASE_URL` (see `frontend/.env.example`).

## Render

`render.yaml` at the repository root:

- `muzaguard-redis`
- `muzaguard-backend`: Docker image from `backend/Dockerfile`, health check `/api/health/`. Startup runs migrations, collectstatic, and `create_demo_users` only when the process is gunicorn or `python`.
- `muzaguard-worker`: same image, command `celery -A config worker -l info --concurrency=2`. It does not migrate. Its `DATABASE_URL`, phone keys, and messaging secrets are copied from the web service. Leave them linked. Generating a new phone key on the worker makes stored numbers unreadable.
- `muzaguard-frontend`: `npm run build`, publish `frontend/dist`, `VITE_API_BASE_URL` pointed at the backend `/api`.

Set `ADMIN_PASSWORD`, `RESCUE_PASSWORD`, and `VIEWER_PASSWORD` on the web service before the first boot if those accounts must not keep a demo password.

## WhatsApp test number

1. In the Meta app, set the callback URL to `https://<backend-host>/api/iks/whatsapp/` and the verify token to `WHATSAPP_VERIFY_TOKEN`.
2. Set `WHATSAPP_APP_SECRET` from the app secret so signed posts are accepted.
3. Subscribe the app once, or inbound messages never arrive even if verification succeeded:

```text
POST https://graph.facebook.com/v21.0/{WABA_ID}/subscribed_apps
Authorization: Bearer {WHATSAPP_ACCESS_TOKEN}
```

`WABA_ID` is `WHATSAPP_BUSINESS_ACCOUNT_ID`.

A test number may have at most five recipient numbers on its allowed list. Sends to any other number fail with Meta error 131030. The dashboard button that sends a test webhook uses the fake sender +1 631 555 1181. Replying to that sender always returns 131030. Use a real handset that you added to the allowed list.

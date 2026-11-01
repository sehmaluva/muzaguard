# Muzaguard Backend

Django + Django REST Framework + **GeoDjango (PostGIS)** API for Muzaguard.

> ⚠️ **Scaffold step.** The project/configuration exists, GeoDjango is wired up,
> and dashboard authentication is implemented- but the domain apps still have no
> business logic, ML, or flood detection implemented yet.

## Stack

- Python **3.12**
- Django (5.1.x)
- Django REST Framework
- `djangorestframework-simplejwt` for dashboard JWT authentication
- `django.contrib.gis` (**GeoDjango**) for spatial queries (proximity, distance
  ranking against flood zones)
- PostgreSQL + **PostGIS** (local or Neon-hosted)

## Placeholder apps

`sensors`, `monitoring`, `forecasting`, `uncertainty`, `alerts`, `rescue`,
`simulation`, `analytics`- registered in `INSTALLED_APPS`. The forecasting app
is implemented as a computation layer over sensor readings; the other listed
apps remain placeholders.

---

## System requirements- GDAL / GEOS (read this first)

GeoDjango is a thin `ctypes` wrapper around the native **GDAL** and **GEOS**
libraries; they must be present on the host (Python packages alone are not
enough). Muzaguard needs `libgdal` and `libgeos_c` available to the loader.

Check whether they're already installed:

```bash
# Any of these printing a path/version means the library is present:
gdalinfo --version            # e.g. "GDAL 3.x.x"
ldconfig -p | grep -E 'libgdal|libgeos_c'
```

Install them if missing:

```bash
# Fedora / RHEL
sudo dnf install gdal gdal-libs geos proj

# Debian / Ubuntu
sudo apt-get install binutils libproj-dev gdal-bin libgdal-dev libgeos-dev

# macOS (Homebrew)
brew install gdal geos proj
```

If the libraries are installed but GeoDjango can't find them, set explicit
paths (the settings module honours these env vars):

```bash
export GDAL_LIBRARY_PATH=/path/to/libgdal.so
export GEOS_LIBRARY_PATH=/path/to/libgeos_c.so
```

---

## Setup

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Choose a database via `.env`

The backend reads a single `DATABASE_URL` (parsed by `dj-database-url`). Switch
targets simply by copying the relevant example to `.env`:

```bash
# Local PostgreSQL/PostGIS
cp .env.local.example .env

# ...or Neon-hosted PostgreSQL/PostGIS
cp .env.neon.example .env
```

Then edit `.env` and fill in real credentials / secret key.

The local example uses your installed PostgreSQL/PostGIS service over the Unix
socket (`DATABASE_URL=postgis:///muzaguard`), not Docker. Use it when the local
database authenticates through your OS user.

### Run

```bash
python manage.py migrate
python manage.py runserver
```

Admin: <http://localhost:8000/admin/>

---

## Dashboard authentication

The React dashboard authenticates with JWT access and refresh tokens:

- `POST /api/auth/login/` with `username` and `password` returns `access` and
  `refresh` tokens.
- `POST /api/auth/refresh/` with a `refresh` token returns a new access token.
- `POST /api/auth/logout/` with a `refresh` token blacklists that refresh
  token. No access token is required, so logout still works once the access
  token has expired.
- `GET /api/auth/me/` with a bearer access token returns the logged-in user,
  profile, and role.

Dashboard accounts use Django's built-in `User` model plus a `core.Profile`
role:

- `admin`: full dashboard access, including the staff user list, the subscriber
  directory (masked phone numbers only), and phone-number changes.
- `rescue_coordinator`: sensor, alert, and rescue triage access. Cannot open
  the staff user list or the subscriber directory.
- `viewer`: read-only dashboard access for supervisors or examiners. Cannot
  open the staff user list or the subscriber directory.

Phone numbers for subscribers, delivery logs, and new reporter records are
encrypted with Fernet (`PHONE_ENCRYPTION_KEY`) and looked up by HMAC-SHA256
(`PHONE_HASH_KEY`) of the normalised E.164 number (Zimbabwe numbers use +263).
Decryption happens only on the server when an SMS or WhatsApp message is sent.
The dashboard returns a mask such as `+263 77 *** **89` to admins. Set both
variables before migrating a production database; local `DJANGO_DEBUG=true`
derives development keys from `DJANGO_SECRET_KEY` when they are blank.
Comma-separate encryption keys to rotate: the first encrypts, and every listed
key can decrypt. Existing reporter values that are already a plain SHA-256
digest cannot be reversed; they are kept in `reporter_phone_legacy_sha256`
and are not usable for inbound matching.

JWT lifetimes default to 30 minutes for access tokens and 7 days for refresh
tokens. Set `JWT_SIGNING_KEY` in the environment for real deployments; the dev
fallback uses `DJANGO_SECRET_KEY`.

Create or refresh local demo users after migrations:

```bash
python manage.py create_demo_users
```

The command prints the demo usernames and passwords to the console.

## Sensors

The Sensors app receives environmental readings from simulated sensor nodes and
will later support real ESP32 hardware using the same API contract.

Main endpoints:

- `POST /api/sensors/readings/` uses the `X-Device-API-Key` header and the
  `MUZAGUARD_DEVICE_API_KEY` environment variable.
- `GET /api/sensors/readings/` and `GET /api/sensors/readings/latest/` use JWT
  authentication and require the existing viewer-or-above permission.

Run the external simulator from the repository root:

```bash
export MUZAGUARD_API_BASE_URL=http://localhost:8000
export MUZAGUARD_DEVICE_API_KEY=change-me
export MUZAGUARD_DEVICE_ID=ESP32-SIM-001
export MUZAGUARD_SENSOR_LAT=-16.123
export MUZAGUARD_SENSOR_LNG=31.456
python scripts/simulate_sensor.py --scenario normal
python scripts/simulate_sensor.py --scenario rising --interval 5
```

`MUZAGUARD_SENSOR_LAT` and `MUZAGUARD_SENSOR_LNG` default to demonstration
coordinates and are not a precise real sensor location. The simulator also
supports `--interval <seconds>` (default `5`) and the `normal`/`rising`
scenarios.

---

## Forecasting

The only operational decision is a rate-of-rise rule, then an optional
one-step corroboration from resident reports.

1. Over `FORECASTING_RATE_WINDOW_MINUTES` (default `60`), compute centimetres
   per minute from the earliest and latest water-level readings in that
   window. The denominator is the actual elapsed time, so the same thresholds
   work for 5-minute, 15-minute, and hourly packets. If the window contains
   only the latest sample, the previous sample is used when it is not older
   than twice the window.
2. Compare that rate with `FORECASTING_RATE_MODERATE_CM_PER_MIN` (default
   `0.2`, which is 12 cm/hour) and `FORECASTING_RATE_HIGH_CM_PER_MIN`
   (default `0.5`, which is 30 cm/hour). The sensor level is `normal`,
   `moderate`, or `high`. Fewer than two usable readings is `unknown`.
3. If at least `IKS_CORROBORATION_MIN_REPORTS` reports (default `2`) at
   confidence `IKS_CORROBORATION_MIN_CONFIDENCE` or higher (default `3`)
   arrived in the last `IKS_CORROBORATION_HOURS` (default `12`) **and** the
   rate is positive, raise the level one step: normal to moderate, or
   moderate to high. High stays high. A flat or falling river is never
   raised, and reports alone never create an alert.

A sampling-gap note uses `FORECASTING_EXPECTED_INTERVAL_MINUTES` (default
`15`, matching the firmware) times `FORECASTING_GAP_TOLERANCE` (default
`1.5`). It does not assume a 5-minute grid and it does not change the level.
Set the expected interval to `60` for an hourly node.

The API endpoints are:

```text
GET /api/forecasting/assessment/<device_id>/
GET /api/forecasting/review/<device_id>/
GET /api/forecasting/assessments/?device_id=<device_id>
```

They require a JWT bearer token from a viewer, rescue coordinator, or admin.
The assessment payload records `corroboration_status` (`raised`, `noted`, or
`none`), whether the level was actually raised, and the contributing report ids.

## Alerts

A new reading that is moderate or high after corroboration queues one pending
alert for coordinator review. Nothing is sent until that alert is approved.
A further reading during the same rise does not queue a duplicate. The event
closes once a later assessment is `normal`, so the next rise can queue again.

Approved alerts are sent by Africa's Talking, with Twilio as the fallback
when that provider is selected. Each delivery stores `created_at` and
`accepted_at` (the provider acceptance time, or the time the successful
response was received).

Africa's Talking is selected automatically. Set both
`AFRICASTALKING_USERNAME` and `AFRICASTALKING_API_KEY` to use the official SDK
(and optionally set `AFRICASTALKING_SENDER_ID`). If either credential is absent,
the app uses a local mock client that logs the SMS and returns a fake sandbox
message ID, so development and tests do not make network calls.

A reading queues the warning itself. The trigger endpoint is still there if a
coordinator wants to queue from the current decision. Celery is not required
for this path:

```text
GET  /api/alerts/latency-trials.csv         viewer, coordinator, or admin
POST /api/alerts/trigger/<device_id>/       rescue coordinator or admin
POST /api/alerts/escalate-check/             admin only
POST /api/alerts/sms/incoming/              public webhook (Africa's Talking / Twilio inbound SMS)
GET  /api/alerts/recipients/                viewer, coordinator, or admin
POST /api/alerts/recipients/                rescue coordinator or admin
GET  /api/alerts/recipients/<id>/           rescue coordinator or admin
PATCH /api/alerts/recipients/<id>/          rescue coordinator or admin
DELETE /api/alerts/recipients/<id>/         rescue coordinator or admin
GET  /api/alerts/?device_id=...&status=sent viewer, coordinator, or admin
GET  /api/alerts/<alert_id>/                 viewer, coordinator, or admin
POST /api/alerts/<alert_id>/approve/        rescue coordinator or admin (broadcasts to database recipients)
POST /api/alerts/<alert_id>/reject/         rescue coordinator or admin
POST /api/alerts/<alert_id>/acknowledge/     rescue coordinator or admin
```

### Community Registration & Ingestion Channels

- **USSD (*384#)**: Multi-level interactive menu via `POST /api/iks/ussd/` supporting self-service alert registration (with Shona or English language choice), registration status check, unsubscription, and IKS flood indicator reporting.
- **Inbound SMS (TXT)**: Public webhook at `POST /api/alerts/sms/incoming/` supporting Africa's Talking and Twilio payloads for keywords `REGISTER`, `JOIN`, `STOP`, `HELP`, and `REPORT [indicator] [confidence]`.
- **Meta WhatsApp Business Platform (Cloud API)**: Webhook at `POST /api/iks/whatsapp/` with `GET` challenge verification. Supports conversational self-registration, field photos, voice notes, and outbound WhatsApp replies/alerts via Meta Graph API (with mock fallback).
- **Dynamic Recipient Resolution**: When an alert is approved, all active registered recipients in `AlertRecipient` are dynamically queried from the database and sent warnings via their preferred channel and language.

### Latency trial (30 or more)

Each alert is one trial. De-duplication keeps a single alert open until a
later assessment is `normal`, so use a new `device_id` per trial or wait
until the level returns to normal before the next rise.

1. Post at least two water-level readings that cross moderate or high
   (firmware default is a post every 15 minutes; a simulator may use a
   shorter interval). Note the station clock when the packet leaves the node
   if you also want the radio delay; the server records receipt separately.
2. Open the dashboard. The stored assessment `created_at` is when the
   decision existed for the dashboard to read.
3. As a coordinator, approve the pending warning and record who approved it.
4. Download `GET /api/alerts/latency-trials.csv` (or the Alert admin action
   "Export latency timestamps (CSV)").

Columns used for the dissertation:

| Column | Meaning |
|---|---|
| `reading_received_at` | Server time the reading was stored |
| `assessment_created_at` | Server time the decision snapshot was stored |
| `alert_queued_at` | Pending alert created |
| `approved_at` / `approved_by` | Coordinator approval |
| `delivery_created_at` | Delivery row written |
| `delivery_accepted_at` | Provider acceptance time, or the time the successful response was received |
| `seconds_reading_to_assessment` | Reading receipt to decision |
| `seconds_approval_to_provider_acceptance` | Approval to provider acceptance |

Repeat until the sheet has at least 30 alert ids. The same fields are on
`GET /api/alerts/<id>/`, `GET /api/alerts/<id>/deliveries/`, and
`GET /api/forecasting/assessments/`.

The acknowledgment endpoint simulates the future USSD "reply to confirm"
flow. It marks an alert acknowledged and records `acknowledged_at`; actual
USSD callbacks and menu/session handling are not implemented.

Create local test recipients (one primary and one secondary) with:

```bash
python manage.py seed_alert_recipients
```

The escalation check finds sent alerts older than `ALERTS_ESCALATION_MINUTES`
(default `15`) that have not been acknowledged, sends contextual follow-up
SMS messages to active secondary recipients, and marks the original alerts as
escalated.

---

## Enabling PostGIS

GeoDjango requires the **PostGIS extension** in the target database.

### Local PostgreSQL

```bash
# Start a local PostGIS (via the repo's docker-compose):
docker compose up -d postgis          # from the repo root

# Or, on an existing local Postgres, enable the extension once per database:
psql -d muzaguard -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

Verify:

```bash
psql -d muzaguard -c "SELECT PostGIS_Version();"
```

### Neon (hosted PostgreSQL)

1. Create a project at <https://neon.tech> and a database.
2. Enable PostGIS by running, in the Neon **SQL Editor** (or via `psql`):

   ```sql
   CREATE EXTENSION IF NOT EXISTS postgis;
   ```

3. Copy the connection string from the Neon dashboard
   (**Connection Details → connection string**). It looks like:

   ```text
   postgresql://<user>:<password>@<endpoint>.neon.tech/<db>?sslmode=require
   ```

4. Put it in `.env` as `DATABASE_URL`, changing the scheme to `postgis://` and
   keeping **`?sslmode=require`** (Neon requires SSL):

   ```text
   DATABASE_URL=postgis://<user>:<password>@<endpoint>.neon.tech/<db>?sslmode=require
   ```

---

## Switching between local and Neon

Because everything is driven by `DATABASE_URL`, switching is just swapping the
active `.env`:

```bash
cp .env.local.example .env    # local PostGIS
# or
cp .env.neon.example  .env    # Neon PostGIS
```

No code changes required.

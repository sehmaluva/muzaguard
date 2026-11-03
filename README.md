# Muzaguard

Flood early warning for Chadereka Ward 1, Muzarabani, Zimbabwe. A river-level node, community reports, and a coordinator-approved warning in Shona and English.

This is a research prototype. It is not a certified warning service. Nothing is sent until a person approves it.

The running system has three parts. There is no flood-forecast model, no satellite flood map, and no automatic send.

## 1. River level

An ESP32 reads an ultrasonic river level and posts it to the API. The flood decision does not use rainfall, soil moisture, or a map.

The rule looks back `FORECASTING_RATE_WINDOW_MINUTES` (default 60). It divides the change in water level by the real minutes between the first and last reading in that window. That rate, in centimetres per minute, is one of three levels:

| Rate | Level |
|---|---|
| Under 0.2 cm/min, flat, or falling | normal |
| 0.2 cm/min up to, but not including, 0.5 | moderate |
| 0.5 cm/min or more | high |

0.2 cm/min is 12 cm/hour. 0.5 cm/min is 30 cm/hour. Fewer than two usable readings is unknown, not a warning. The same thresholds apply whether the node posts every 15 minutes or about once an hour. Defaults live in `backend/config/settings.py`. The rule itself is `backend/apps/forecasting/fallback.py`.

## 2. Community reports (IKS)

Residents describe what they see by USSD, WhatsApp, or SMS. Matching is a dictionary, not a model: `backend/apps/iks/keywords.py`. English and Shona phrases map to indicator codes (`ants_moving`, `birds_leaving`, `continuous_rain`, `frogs_calling`, `hippos_leaving`, `river_muddy`). A phrase matches only as whole words.

- `river_muddy 4` is the code-plus-confidence form. Confidence must be 1 to 5.
- Other text is matched against the dictionary. If the sentence has no confidence, the stored confidence is 3.
- Words that match nothing are saved for a coordinator and do not count toward a level change.
- WhatsApp also accepts a photo or a voice note. The file is stored in Postgres. Document and video messages are refused.

A coordinator can also file a report on the dashboard.

Corroboration (`backend/apps/iks/services.py` and `backend/apps/forecasting/decision.py`): if at least 2 classified reports with confidence 3 or higher arrive within 12 hours, and the river rate is positive, the level moves up one step (normal to moderate, or moderate to high). High stays high. A flat or falling river is not raised. Reports alone never create an alert.

## 3. Coordinator-approved alerts

A moderate or high decision queues one pending warning. A second reading during the same rise does not queue another. The rise closes when a later assessment is normal.

A rescue coordinator or an admin approves or rejects the warning and records why. Approval sends the Shona and English text by SMS (Africa's Talking, or Twilio if that provider is selected) and by WhatsApp, using each recipient's language and channel. There is no tiered automatic send.

Only recipients who finished registration and are still subscribed receive the broadcast.

## Registration

Someone who wants warnings answers six questions, in this order:

1. Language: English or Shona.
2. Full name, 2 to 60 characters.
3. Ward. The list is `1` Ward 1 Chadereka and `2` Other, in `backend/apps/alerts/registration.py`.
4. Village, 2 to 60 characters.
5. Role: community member, village head, or ward coordinator.
6. Privacy consent. They press 1. The text is the notice in `backend/apps/core/onboarding.py`.

The role is what the person says they are. It does not create a dashboard login and it does not change who can approve a warning.

The system does not ask for an ID number, age, or gender.

**USSD** (`POST /api/iks/ussd/`). One question per screen in one Africa's Talking session. Each screen is at most 182 characters, in the chosen language. A bad answer is asked again. The last screen shows the masked phone, name, ward, village, and how to send STOP or KANZURA. If the session drops, nothing is saved.

**WhatsApp** (`POST /api/iks/whatsapp/`). `hi`, `register`, `join`, or `nyoresa` starts the questions. One question per message. The current step is stored, so the person can answer later. `menu` or `restart` starts over. `stop` or `kanzura` opts out at any step. Until registration is finished, a message is an answer, not a flood report. The closing message repeats their details and how to send a report. Someone who is already registered and sends `hi` is told they are registered, and can send `update` to answer again.

**SMS** (`POST /api/alerts/sms/incoming/`). One message, for example `REG Tendai Moyo, Ward 1, Mapurazi village`. `NYORESA` is the Shona keyword. Fields are comma-separated: name, ward, village, and an optional role. A message that cannot be read gets a format example. The reply says that sending REG means they accept the privacy notice, and it includes that notice. The phone in the reply is masked.

## Dashboard

React and Vite. After sign-in the shell reloads readings, the current decision, alerts, reports, and the unread-report count every 15 seconds. The community directory polls on the same interval. Opening a report marks it read; `GET /api/iks/reports/unread-count/` is the badge on Indigenous Knowledge.

Roles:

- `admin` sees the recipient directory and can edit name, ward, village, community role, registration status, and (separately) the phone number.
- `rescue_coordinator` reviews warnings and can file a focal-person report. They cannot open the directory.
- `viewer` can read the dashboard, including the unread count.

## Privacy

Phone numbers are encrypted with Fernet (`PHONE_ENCRYPTION_KEY`) and looked up by an HMAC (`PHONE_HASH_KEY`) of the E.164 form. Zimbabwe numbers are stored as `+263…`. The API and the logs show a mask such as `+263 77 *** **89`. Only an admin can change a stored number, and that change is audited.

`PHONE_ENCRYPTION_KEY` and `PHONE_HASH_KEY` on `muzaguard-backend` and `muzaguard-worker` must be the same pair. Do not change either value after a number has been stored. A new key cannot read the old ciphertext, and a new hash will not find the person. To rotate encryption only, put the new secret first and keep the old one, comma-separated. The hash key is not rotated that way.

Local `DJANGO_DEBUG=true` derives development keys from `DJANGO_SECRET_KEY` when the two variables are blank. Production (`DJANGO_DEBUG=false`) requires both to be set.

## Render

`render.yaml` defines Redis, `muzaguard-backend` (Docker, health check `/api/health/`), `muzaguard-worker` (same image, Celery), and `muzaguard-frontend` (static build). The web container runs `python manage.py migrate` on startup (`backend/entrypoint.sh`). The worker does not. Apply migrations by deploying the web service.

Copy `PHONE_ENCRYPTION_KEY` and `PHONE_HASH_KEY` from the web service onto the worker. The blueprint already does that. Do not generate a second pair for the worker.

The variable list is in [backend/README.md](backend/README.md). Do not commit real secrets.

## WhatsApp (Meta test number)

The webhook is `https://<backend-host>/api/iks/whatsapp/`.

- Verify token: `WHATSAPP_VERIFY_TOKEN` (the blueprint default is a placeholder, not a secret you should reuse in production).
- App secret: `WHATSAPP_APP_SECRET`, checked as `X-Hub-Signature-256`. Production rejects a post when this is unset.
- A Meta test number can message at most five numbers, and only numbers on that allowed list. A send to anyone else fails with error 131030.
- Inbound messages are not delivered until the app is subscribed once: `POST https://graph.facebook.com/{version}/{WABA_ID}/subscribed_apps` with the access token. `WABA_ID` is `WHATSAPP_BUSINESS_ACCOUNT_ID`. The GET verification handshake is not this step.
- The Test button in the Meta dashboard posts a sample from the fake sender +1 631 555 1181. A reply to that sender always fails with 131030. That failure does not mean the webhook is broken. Test with a real number that is on the allowed list.

## Local start

Python 3.12, Node 18 or newer, and PostgreSQL with PostGIS. Redis is required for the Celery worker, not for approving a warning in the web process.

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill DATABASE_URL and the phone keys
python manage.py migrate
python manage.py runserver

cd ../frontend
npm install
cp .env.example .env          # VITE_API_BASE_URL
npm run dev
```

Details, including the ESP32 sketch and the env files, are in [backend/README.md](backend/README.md), [frontend/README.md](frontend/README.md), and [iot/esp32/README.md](iot/esp32/README.md).

## Author

Malvin T. Machingura, Software Engineering, Bindura University of Science Education. Dissertation project.

The repository has no licence file.

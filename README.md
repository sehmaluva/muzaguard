# Muzaguard

An IoT and explainable ML flood early warning system for Chadereka Ward 1, Muzarabani District, Zimbabwe. It combines a low-cost river and rainfall sensor node, community-reported Indigenous Knowledge Systems (IKS) indicators, a machine learning flood-risk model with SHAP explanations, and human-approved SMS alerts in Shona and English.

**Status:** research prototype. Evaluated in laboratory and simulated flood scenarios, with the Africa's Talking sandbox for SMS and USSD. Not a certified warning service.

## The problem

Chadereka Ward 1 floods, but it has no locally operated system that monitors the river, predicts floods and delivers a warning residents can understand in time. River level and rainfall are not continuously monitored. Local flood knowledge is not recorded anywhere digital. ML models are often opaque, so decision makers do not trust them. Warning channels may not reach everyone.

## What it does

- **Senses.** An ESP32 node measures river level (ultrasonic) and rainfall and sends timestamped readings to the backend.
- **Validates.** The backend checks readings and flags missing or implausible values.
- **Collects local knowledge.** Residents report flood indicators by USSD. Trained focal persons can enter reports through a web page.
- **Decides.** A rate-of-rise rule classifies the river as normal, moderate, or high from centimetres per minute over a time window (defaults 0.2 and 0.5 cm/min).
- **Corroborates.** When enough resident reports agree with a rising sensor trend, the level is raised one step (normal to moderate, or moderate to high). Reports never raise or create an alert when the sensor is flat or falling.
- **Keeps a human in the loop.** A reviewer approves or rejects every alert on a dashboard. Each decision and its reason is logged.
- **Alerts.** Approved alerts go out by SMS in Shona and English.

## Architecture

Five layers:

1. **Sensing.** ESP32, waterproof ultrasonic level sensor, rainfall input (tipping bucket or reed switch), BME280, RTC module.
2. **Ingestion and storage.** Django REST Framework, PostgreSQL with PostGIS, Redis.
3. **Decision.** Django rate-of-rise rule and IKS corroboration. A coordinator approves SMS before it is sent.
4. **Messaging.** Africa's Talking SMS and USSD (sandbox).
5. **Reviewer dashboard.** React, with a map of sensor and report locations.

Offline supporting data: MERIT DEM (terrain), CHIRPS (satellite rainfall) and Sentinel-1 SAR (flood extent labels), processed with Google Earth Engine or QGIS.

## Requirements

Functional:

| ID | Requirement |
|---|---|
| FR1 | Node measures river level and rainfall and transmits timestamped readings |
| FR2 | Backend validates, stores and flags missing or implausible readings |
| FR3 | Residents report indicator, location, time and confidence by USSD. Focal persons can do the same on the web |
| FR4 | Model classifies risk as normal, watch, elevated or high and shows SHAP reasons |
| FR5 | Corroboration rule raises review priority when reports agree with sensors |
| FR6 | Reviewer approves or rejects each alert, and the decision and reason are logged |
| FR7 | Approved alerts go out by SMS in Shona and English |

Non-functional: median system alert latency of 60 seconds or less (a design target, not a published standard), phone numbers encrypted at rest with a keyed lookup hash, operation on basic handsets, low hardware cost, and an audit log of every approval and phone-number change.

## Getting started

Prerequisites: **Python 3.12**, **Node 18+**, and (optionally) **Docker** for the
local PostGIS + Redis services.

```bash
# 1. Backend  (see backend/README.md for PostGIS / Neon setup)
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.local.example .env        # or .env.neon.example for a Neon database
python manage.py migrate
python manage.py runserver

# 2. Frontend (see frontend/README.md)
cd frontend
npm install
cp .env.example .env
npm run dev

# 3. Local infrastructure (PostGIS + Redis)- optional
docker compose up -d postgis redis
```

**Sensor node:** flash the ESP32 firmware, set the Wi-Fi or cellular credentials and the backend ingest URL, and calibrate level readings against a manual staff gauge before trusting them.

## Data and modelling notes

- Labels are defined from the future, for example a documented flood or a Sentinel-1 flood extent within the next six hours or the next available scene. They are never derived from the threshold rule used as a baseline.
- Features use past data only: lagged rainfall windows, river level and rate of rise. Normalisation uses training statistics only.
- Baselines are persistence and a configurable threshold rule.
- Validation is rolling-origin with at least six folds. MCC is the primary metric, with precision, recall and F1 reported beside it.
- Flood events are rare, so results can be unstable. Treat any accuracy figure with care.

## Evaluation targets

| Hypothesis | Test |
|---|---|
| H1 | Model MCC beats baselines (paired Wilcoxon, 5% level) |
| H2 | Median alert latency is 60 seconds or less (at least 30 trials) |
| H3 | Mean SUS score of the USSD flow is above 68 |
| H4 | Terrain and satellite rainfall features improve MCC over sensor and gauge features |

## Privacy and safety

- Phone numbers are stored as hashed identifiers. No personal data beyond what the study needs is collected.
- Test messages are marked as simulations and sent only to a whitelist of test recipients.
- Every alert needs human approval. Do not wire the model directly to the messaging layer.
- Resident knowledge is recorded with consent and attributed to its holders.

## Limitations

- Evaluated in laboratory and simulated scenarios, not a full flood season.
- Live USSD shortcodes carry regulatory and hosting costs, so the gateway runs in a sandbox.
- Sentinel-1 revisit times can miss short flash floods, and CHIRPS is coarse relative to a single ward.
- Indicators found elsewhere may not apply to Chadereka Ward 1, so the IKS register must come from local consultation.

## Author

Malvin T. Machingura, Software Engineering, Bindura University of Science Education. Dissertation project.

## Licence

Add your licence here.

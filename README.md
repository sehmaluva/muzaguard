# Muzaguard

**Muzaguard** is a classroom/research prototype for a flood early-warning system for Chadereka Ward 1. It ingests water-level and rainfall readings, accepts indigenous-knowledge reports by USSD, WhatsApp, and a focal-person page, and shows a LightGBM explanation beside threshold and persistence baselines. SMS in Shona and English is sent only after a person approves the warning.

> ⚠️ **Status: Step 1- project scaffold only.**
> This repository currently contains only the project structure and development
> environment. No application functionality has been implemented yet.

---

## Vision

Muzaguard will eventually contain:

- **IoT environmental sensing**- ESP32 + ultrasonic water-level, rain, and soil-moisture sensors
- **Flood detection**- real-time thresholding and classification of sensor streams
- **CNN-LSTM forecasting**- short-horizon water-level / flood prediction
- **Uncertainty estimation**- MC-Dropout / Bayesian approximation over forecasts
- **Confidence-gated decisions**- act only when model confidence clears a threshold
- **Rate-of-rise fallback**- deterministic safety net when the model is uncertain
- **Sensor dropout simulation**- measuring model robustness under degraded/missing sensors
- **GIS visualization**- PostGIS-backed spatial queries (proximity, distance ranking)
- **Rescue coordination and triage**- routing responders to affected zones
- **Alerts and dissemination**- SMS / USSD notifications

---

## Monorepo layout

```text
muzaguard/
├── backend/        # Django + DRF + GeoDjango (PostGIS) API
├── frontend/       # React + TypeScript + Vite dashboard
├── ml/             # CNN-LSTM forecasting, uncertainty, evaluation
├── iot/            # ESP32 firmware (sensors, buzzer, LEDs)
├── data/           # raw / processed / synthetic datasets (git-ignored contents)
├── experiments/    # sensor-dropout & evaluation experiments + results
├── docs/           # architecture / research / api documentation
├── docker-compose.yml
├── .env.example
└── README.md
```

Each top-level component carries its own `README.md` with component-specific setup.

---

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

---

## License

Classroom / research prototype- not for production use.

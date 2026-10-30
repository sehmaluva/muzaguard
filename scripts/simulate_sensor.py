#!/usr/bin/env python3
"""Post simulated Muzaguard sensor readings as an external device."""

import argparse
import os
import random
import sys
import time
from datetime import datetime, timezone

import requests


def env_required(name):
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def build_reading(state, scenario, rng):
    rainfall = max(0.0, rng.gauss(0.8 if scenario == "normal" else 2.0, 1.2))
    if rng.random() < 0.12:
        rainfall += rng.uniform(4.0, 14.0)
    state["soil"] = min(98.0, max(20.0, state["soil"] + rainfall * 0.12 + rng.gauss(0, 0.25)))
    if scenario == "rising":
        state["water"] += rng.uniform(2.0, 5.0) + rainfall * 0.08
    else:
        state["water"] = 30.0 + rng.gauss(0, 1.4)
    return {
        "location": {"lat": state["lat"], "lng": state["lng"]},
        "water_level_cm": round(max(0.0, state["water"] + rng.gauss(0, 0.8)), 1),
        "rainfall_mm": round(rainfall, 1),
        "temperature_c": round(26.0 + rng.gauss(0, 1.2), 1),
        "humidity_pct": round(min(99.0, max(30.0, 65.0 + rainfall * 1.5 + rng.gauss(0, 2.0))), 1),
        "soil_moisture_pct": round(state["soil"], 1),
        "battery_voltage": round(4.85 + rng.uniform(-0.03, 0.03), 2),
        "is_simulated": True,
        "data_quality_flags": {
            "water_level_valid": True,
            "rainfall_valid": True,
            "soil_moisture_valid": True,
            "dht_valid": True,
            "gps_fix": True,
            "satellites": 8,
            "rain_detected": rainfall > 0.5,
            "buzzer_active": state["water"] > 140.0,
        },
        "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--scenario", choices=("normal", "rising"), default="normal")
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("--interval must be positive")
    return args


def main():
    args = parse_args()
    try:
        base_url = env_required("MUZAGUARD_API_BASE_URL").rstrip("/")
        api_key = env_required("MUZAGUARD_DEVICE_API_KEY")
        device_id = env_required("MUZAGUARD_DEVICE_ID")
        lat = float(os.environ.get("MUZAGUARD_SENSOR_LAT", "-16.123"))
        lng = float(os.environ.get("MUZAGUARD_SENSOR_LNG", "31.456"))
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    state = {"water": 30.0, "soil": 60.0, "lat": lat, "lng": lng}
    rng = random.Random()
    endpoint = f"{base_url}/api/sensors/readings/"
    print(f"Starting {device_id} simulator ({args.scenario}, every {args.interval:g}s)")
    try:
        while True:
            reading = build_reading(state, args.scenario, rng)
            try:
                response = requests.post(
                    endpoint,
                    json={"device_id": device_id, **reading},
                    headers={"X-Device-API-Key": api_key},
                    timeout=10,
                )
                response.raise_for_status()
                try:
                    response.json()
                except ValueError as exc:
                    raise requests.RequestException("API returned malformed JSON") from exc
                print(
                    f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] POSTED "
                    f"device={device_id} water={reading['water_level_cm']:.1f}cm "
                    f"rain={reading['rainfall_mm']:.1f}mm "
                    f"soil={reading['soil_moisture_pct']:.1f}% status={response.status_code}",
                    flush=True,
                )
            except requests.RequestException as exc:
                print(f"Request failed: {exc}", file=sys.stderr, flush=True)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("Simulator stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

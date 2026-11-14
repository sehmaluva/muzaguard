#!/usr/bin/env python3
"""Post sensor readings as an external device.

The server ignores is_simulated on this payload. A station posts as a real
node unless it was created with `manage.py seed_demo_nodes --confirm-simulated`.
That command is the only simulated-node seed, and those nodes do not send SMS.
"""

import argparse
import os
import random
import sys
import time
from datetime import datetime, timezone

import requests


def build_reading(state, scenario, rng, step_index):
    rainfall = 0.0
    rain_detected = False

    if scenario == "normal":
        rainfall = max(0.0, rng.gauss(0.5, 0.4))
        state["water"] = 15.0 + rng.gauss(0, 1.0)
        state["soil"] = min(75.0, max(40.0, state["soil"] + rng.gauss(0, 0.2)))
    elif scenario == "rising":
        rainfall = max(0.0, rng.gauss(6.0, 1.5))
        state["soil"] = min(98.0, state["soil"] + rainfall * 0.15 + rng.gauss(0, 0.3))
        state["water"] += rng.uniform(3.0, 7.0)
        rain_detected = rainfall > 1.0
    elif scenario == "flash_flood":
        # Scripted 60-second flood demonstration cycle (at 3-4s intervals):
        # Steps 0-4 (0-15s): Normal baseline (~30-35cm)
        # Steps 5-11 (15-35s): Cloudburst rain + Surge to 130cm (triggers MODERATE)
        # Steps 12-18 (35-55s): Critical Flood peak to 220cm (triggers HIGH danger + buzzer + alert queue)
        # Steps 19+ (55s+): Cresting & high danger
        cycle_step = step_index % 25
        if cycle_step < 5:
            # Baseline calm
            state["water"] = 15.0 + rng.gauss(0, 0.8)
            rainfall = 0.0
        elif cycle_step < 12:
            # Sudden heavy rain & rising
            rainfall = round(rng.uniform(15.0, 32.0), 1)
            state["water"] += rng.uniform(12.0, 18.0)
            rain_detected = True
        elif cycle_step < 18:
            # Severe flood surge peak
            rainfall = round(rng.uniform(25.0, 48.0), 1)
            state["water"] += rng.uniform(14.0, 22.0)
            rain_detected = True
        else:
            # Dangerous high plateau
            rainfall = round(rng.uniform(2.0, 8.0), 1)
            state["water"] = max(
                195.0, min(240.0, state["water"] + rng.gauss(-1.5, 2.0))
            )
            rain_detected = rainfall > 3.0

        state["soil"] = min(99.0, max(45.0, 45.0 + (state["water"] / 240.0) * 50.0))

    water_level = round(max(0.0, state["water"]), 1)
    buzzer_active = water_level >= 140.0 or rain_detected

    return {
        "location": {"lat": state["lat"], "lng": state["lng"]},
        "water_level_cm": water_level,
        "rainfall_mm": round(rainfall, 1),
        "temperature_c": round(25.5 + rng.gauss(0, 0.8), 1),
        "humidity_pct": round(
            min(99.0, max(30.0, 60.0 + rainfall * 1.2 + rng.gauss(0, 1.5))), 1
        ),
        "soil_moisture_pct": round(state["soil"], 1),
        "battery_voltage": round(4.85 + rng.uniform(-0.02, 0.02), 2),
        "is_simulated": True,
        "data_quality_flags": {
            "water_level_valid": True,
            "rainfall_valid": True,
            "soil_moisture_valid": True,
            "dht_valid": True,
            "gps_fix": True,
            "satellites": 8,
            "rain_detected": rain_detected,
            "buzzer_active": buzzer_active,
        },
        "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default=os.environ.get("MUZAGUARD_API_BASE_URL", "http://localhost:8000"),
        help="Backend base URL (e.g. http://localhost:8000, https://snorkel-strenuous-spruce.ngrok-free.dev, or Render URL)",
    )
    parser.add_argument(
        "--key",
        default=os.environ.get("MUZAGUARD_DEVICE_API_KEY", "change-me"),
        help="Device API key (default: from MUZAGUARD_DEVICE_API_KEY or 'change-me')",
    )
    parser.add_argument(
        "--device",
        default=os.environ.get("MUZAGUARD_DEVICE_ID", "ESP32-SIM-001"),
        help="Device identifier (default: ESP32-SIM-001 or ESP32-STATION-01)",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=None,
        help="Transmission interval in seconds (overrides --hours if set)",
    )
    parser.add_argument(
        "--hours",
        type=float,
        default=1.0,
        help="Transmission interval in hours (e.g. 1.0 or 5.0, default: 1.0)",
    )
    parser.add_argument(
        "--scenario",
        choices=("normal", "rising", "flash_flood"),
        default="flash_flood",
        help="Simulation scenario: 'normal', 'rising', or 'flash_flood' (default: flash_flood)",
    )
    args = parser.parse_args()
    effective_interval = (
        args.interval if args.interval is not None else args.hours * 60.0
    )
    if effective_interval <= 0:
        parser.error("interval must be positive")
    args.effective_interval = effective_interval
    return args


def main():
    args = parse_args()
    base_url = args.url.rstrip("/")
    api_key = args.key
    device_id = args.device

    lat = float(os.environ.get("MUZAGUARD_SENSOR_LAT", "-16.123"))
    lng = float(os.environ.get("MUZAGUARD_SENSOR_LNG", "31.456"))

    state = {"water": 32.0, "soil": 55.0, "lat": lat, "lng": lng}
    rng = random.Random()
    endpoint = f"{base_url}/api/sensors/readings/"

    print("=" * 68)
    print("MuzaGuard telemetry demo simulator")
    print(f" Target Endpoint : {endpoint}")
    print(f" Device ID       : {device_id}")
    print(
        f" Scenario        : {args.scenario} (Interval: {args.effective_interval:g}s / {args.effective_interval/60.0:.2f}h)"
    )
    print(f" Coordinate      : ({lat}, {lng}) Chadereka Ward 1")
    print("=" * 68)
    print("Tip: Keep the web dashboard open to watch the live hydrograph update!\n")

    step = 0
    try:
        while True:
            reading = build_reading(state, args.scenario, rng, step)
            step += 1
            payload = {"device_id": device_id, **reading}
            try:
                response = requests.post(
                    endpoint,
                    json=payload,
                    headers={"X-Device-API-Key": api_key},
                    timeout=10,
                )
                status_emoji = "✅" if response.status_code == 201 else "⚠️"
                water = reading["water_level_cm"]
                rain = reading["rainfall_mm"]
                risk_tag = (
                    "🚨 [CRITICAL FLOOD]"
                    if water >= 140.0
                    else (
                        "⚡ [MODERATE WARNING]" if water >= 75.0 else "🟢 [NORMAL SAFE]"
                    )
                )

                print(
                    f"{status_emoji} [{datetime.now().strftime('%H:%M:%S')}] #{step:02d} "
                    f"Water: {water:5.1f}cm | Rain: {rain:4.1f}mm | Soil: {reading['soil_moisture_pct']:4.1f}% "
                    f"{risk_tag} -> HTTP {response.status_code}",
                    flush=True,
                )
            except requests.RequestException as exc:
                print(
                    f"❌ Connection error to {endpoint}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )

            time.sleep(args.effective_interval)
    except KeyboardInterrupt:
        print("\nSimulator stopped by user.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

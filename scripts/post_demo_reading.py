#!/usr/bin/env python3
"""Post one demo water-level reading so the dashboard can be rehearsed without the ESP32.

The device key is read from MUZAGUARD_DEVICE_API_KEY. It is not written here
and it is not printed.
"""

import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    key = os.environ.get("MUZAGUARD_DEVICE_API_KEY", "").strip()
    if not key:
        print("Set MUZAGUARD_DEVICE_API_KEY. This script does not contain a key.", file=sys.stderr)
        return 1
    base = os.environ.get("MUZAGUARD_API_BASE", "http://127.0.0.1:8000/api").rstrip("/")
    device = os.environ.get("MUZAGUARD_DEMO_DEVICE_ID", "ESP32-STATION-01").strip() or "ESP32-STATION-01"
    try:
        water = float(os.environ.get("MUZAGUARD_DEMO_WATER_CM", "40"))
    except ValueError:
        print("MUZAGUARD_DEMO_WATER_CM must be a number.", file=sys.stderr)
        return 1
    payload = {
        "device_id": device,
        "water_level_cm": water,
        "temperature_c": 24.0,
        "humidity_pct": 60.0,
        "data_quality_flags": {
            "water_level_valid": True,
            "rainfall_valid": False,
            "dht_valid": True,
            "gps_fix": False,
            "gps_fix_stale": False,
            "satellites": 0,
            "rain_detected": False,
            "buzzer_active": False,
        },
    }
    request = urllib.request.Request(
        f"{base}/sensors/readings/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Device-API-Key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        print(f"Post failed ({exc.code}). {detail}", file=sys.stderr)
        return 1
    print(f"Posted {body.get('water_level_cm')} cm for {body.get('device_id')} at {body.get('recorded_at')}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

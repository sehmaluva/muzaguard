# ESP32 river-level node

The firmware is the Arduino sketch `src/sketch_oct27a/sketch_oct27a.ino`. It reads sensors and posts JSON to `POST /api/sensors/readings/`. It does not decide the flood level and it does not send SMS or WhatsApp.

The backend flood rule uses `water_level_cm` only, over a 60-minute window, with thresholds 0.2 and 0.5 cm/min. Rain, soil moisture, temperature, and humidity are stored with the reading and do not change that level. A buzzer in the sketch (140 cm, or a local rain reading) is a noise on the node. It is not a Muzaguard warning.

## Before you flash

In the sketch, set:

- `WIFI_SSID` and `WIFI_PASSWORD` for the station network.
- `API_ENDPOINT` to `https://<your-backend>/api/sensors/readings/`.
- `DEVICE_API_KEY` to the same string as `MUZAGUARD_DEVICE_API_KEY` on the server. The sketch sends it as `X-Device-API-Key`.
- `DEVICE_ID` to the station name you want on the dashboard.

`TRANSMIT_INTERVAL_MINUTES` defaults to 15, so a 60-minute window usually holds several samples. Override it at build time with `-D TRANSMIT_INTERVAL_MINUTES=60` for an hourly post. The rate rule divides by the real elapsed minutes, so the 0.2 and 0.5 cm/min thresholds stay the same.

`SENSOR_INSTALL_HEIGHT_CM` is the distance from the ultrasonic sensor down to the empty bed. The posted water level is that height minus the measured distance. Calibrate it against a staff gauge before treating the numbers as river level.

The sketch adds `recorded_at` in UTC after NTP sync. If the clock is not synced, it omits the field and the server stamps the arrival time.

If the GPS has no fix, the sketch still sends a fixed coordinate. That coordinate is not a surveyed gauge. Do not treat it as the station location.

## Pins in the sketch

| Pin | Use |
|---|---|
| D4 | DHT11 temperature and humidity |
| D5 / D18 | Ultrasonic trigger / echo (JSN-SR04T or HC-SR04) |
| D23 | Buzzer |
| D34 / D35 | Rain analog / rain digital |
| D32 | Soil moisture analog |
| RX2 / TX2 (16 / 17) | GPS |

Wiring photos are in `docs/` next to this file. They are photographs of a bench setup, not a GIS layer.

## What gets posted

`device_id`, optional `recorded_at`, `location`, `water_level_cm`, `rainfall_mm`, `temperature_c`, `humidity_pct`, `soil_moisture_pct`, `battery_voltage`, and `data_quality_flags`. A successful create is HTTP 201.

# IoT- ESP32 Firmware

Firmware for Muzaguard's field sensing node.

> ⚠️ **Scaffold only.** No firmware is implemented yet- this directory only
> prepares the structure (intended for a PlatformIO project).

## Planned hardware

- **ESP32** microcontroller
- **JSN-SR04T** waterproof ultrasonic water-level sensor
- **Rain sensor**
- **Soil-moisture sensor**
- **Buzzer** (audible alert)
- **3 × LEDs** (status / alert-level indication)

## Layout

```text
iot/esp32/
├── src/       # firmware source (main application)
├── include/   # project headers
├── lib/       # private/vendored libraries
└── README.md
```

A `platformio.ini` and source files will be added in a later step.

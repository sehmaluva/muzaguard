/*
  MuzaGuard ESP32 weather + flood alarm station
  Board: ESP32 Dev Module, Serial Monitor at 115200

  Libraries (Library Manager):
    - DHT sensor library (Adafruit)
    - Adafruit Unified Sensor (Adafruit)
    - TinyGPSPlus (Mikal Hart)   (only used if USE_GPS = true)

  WiFi + MuzaGuard upload: fill in the 5 values in the "WiFi + MuzaGuard" block.
  ESP32 only joins 2.4 GHz WiFi (a phone hotspot works).

  ======================= HARDWARE WIRING (read first) =======================
  Brownout resets were seen when the buzzer, red LED and WiFi transmit all ran
  at once on USB power. The firmware now spreads the load (see POWER RULES), but
  the wiring must also be safe:

  Buzzer (active, GPIO23):
    Preferred: GPIO23 -> 1 kOhm -> base of NPN transistor (2N2222 / BC547),
               emitter -> GND, buzzer + -> 5V, buzzer - -> collector.
    Without a transistor (current bench build): GPIO23 -> 100-220 Ohm resistor
               -> buzzer + , buzzer - -> GND. Quieter, but protects the pin.
  LEDs (red GPIO14, amber GPIO27, green GPIO25/GPIO26):
    Each LED needs its own 220-330 Ohm resistor (red-red-brown or
    orange-orange-brown). NOT 10 Ohm: 10 Ohm lets ~100 mA try to flow, far more
    than a GPIO pin can give, and is enough on its own to cause resets.
  Supply decoupling:
    470-1000 uF electrolytic capacitor across the ESP32 5V (VIN) and GND pins,
    as close to the board as possible, stripe (negative) to GND. Use a short,
    thick USB cable or a 5V 2A charger / power bank, not a USB hub.
  HC-SR04 ultrasonic (TRIG GPIO5, ECHO GPIO18):
    VCC on 5V. ECHO is a 5V signal: use a divider ECHO -> 1 kOhm -> GPIO18,
    GPIO18 -> 2 kOhm -> GND (gives ~3.3V).
  DHT11 (GPIO4):
    VCC 3.3V, DATA with a 4.7-10 kOhm pull-up to 3.3V (most 3-pin DHT11
    modules already have one on the board).
  Rain plate (AO GPIO34, DO GPIO35): module VCC 3.3V. AO is analog, wet = lower.
  GPS: not in the current hardware list, so USE_GPS = false.

  ======================= POWER RULES (what the code does) ===================
  1. Buzzer and red LED take turns, never on together. Two local alarm sounds:
       WATCH  (slow):   200 ms beep -> 200 ms red LED -> 1.6 s quiet, every 2 s
       DANGER (urgent): 150 ms beep -> 150 ms red LED -> repeat (ti-ti-ti-ti)
     Rain start: 3 short chirps, only when there is no water alarm.
  2. Whenever the buzzer is on, the amber LED is also switched off.
  3. While WiFi is transmitting (every HTTP POST, live or backlog flush), the
     buzzer, red and amber LEDs are forced OFF and restored afterwards.
     (WiFi TX is the biggest current spike, up to ~250 mA; TX power is also
     lowered to 15 dBm.)
  4. Sensors are read one after another, never together:
       5 ultrasonic pings (60 ms apart) -> 50 ms -> DHT11 -> 50 ms -> rain plate.
     A ping or DHT read only starts while the buzzer is off AND the next beep
     is at least 35 ms away, i.e. in the LED phase or the quiet gap. In DANGER
     that still leaves ~115 ms in every 300 ms, so 5 pings take about 1.5 s.
  5. Only ONE green LED is on at a time in the normal state: G1 and G2 swap
     every second (a "heartbeat"). Same current as one LED, and if the swapping
     stops, the program has frozen.
  6. The start-up self-test lights each output one at a time.
  Worst case at any moment: buzzer alone, or red LED + amber LED, or one green
  + amber (all with proper resistors: a few mA per LED).

  ======================= OFFLINE CACHE (store-and-forward) ==================
    If a reading cannot be delivered (no WiFi, server unreachable, timeout,
    5xx, 401/403/404) it is saved to flash (LittleFS file /backlog.bin, a ring
    buffer of CACHE_MAX_READINGS slots). Oldest readings are dropped when full.
    The ring position is kept in NVS (Preferences), so the backlog survives a
    power cut or reboot. When the server answers again, the live reading is
    sent first, then the backlog is sent oldest-first, CACHE_FLUSH_BATCH
    readings every CACHE_FLUSH_EVERY_MS, stopping at the first failure.
    Every reading carries "recorded_at" (ISO-8601, +02:00) from NTP, so the
    server files late readings at the time they were measured.
    Board setting: Tools > Partition Scheme must include a SPIFFS/LittleFS
    partition (the default "Default 4MB with spiffs" works).

  ======================= DUPLICATE DETECTION ================================
    Each reading gets a stable id when it is MEASURED:
      data_quality_flags.client_seq = "<boot_id>-<seq>"  (e.g. "12-345")
    boot_id goes up by one every power-up (kept in NVS), seq counts readings
    since that power-up. If the server saves a reading but its reply is lost,
    the station resends it later with the SAME client_seq, so duplicates can be
    found in analysis (same device_id + client_seq). The backend stores
    data_quality_flags as-is, so no backend change is needed.
    data_quality_flags.reset_reason records why the board last restarted
    (e.g. "brownout"), so power resets can be counted from the data.
*/

#include <DHT.h>
#include <TinyGPSPlus.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <esp_system.h>
#include <time.h>

// ---------- WiFi + MuzaGuard (fill these in) ----------
const char* WIFI_SSID   = "YourWiFiName";
const char* WIFI_PASS   = "YourWiFiPassword";
const char* API_URL     = "https://muzaguard-backend.onrender.com/api/sensors/readings/";
                          // laptop on hotspot: "http://10.25.x.x:8000/api/sensors/readings/"
const char* DEVICE_KEY  = "change-me";        // must match MUZAGUARD_DEVICE_API_KEY on the server
const char* NODE_KEY    = "";                 // station key from the dashboard, or leave "" if none
const char* DEVICE_ID   = "your-device-id";   // exactly as registered on the Monitoring Nodes page
const bool  USE_WIFI    = true;

// How often a reading is sent to the server.
//   15 s  = bench trials (default here)
//    5 s  = network-loss experiment (fills the cache quickly)
//    5 min = field deployment value
const unsigned long SEND_EVERY_MS = 15UL * 1000UL;

// Distance from the HC-SR04 face down to the bottom of the tank when empty.
// Water level sent to the server = SENSOR_HEIGHT_CM - measured distance.
const float SENSOR_HEIGHT_CM = 30.0;  // 30 cm bench tank

// ---------- Offline cache + clock ----------
const int  CACHE_MAX_READINGS = 300;              // ring buffer size; oldest dropped when full
const int  CACHE_SLOT_BYTES   = 640;              // one reading per slot (payload is ~550 bytes max)
const int  CACHE_FLUSH_BATCH  = 10;               // backlog readings sent per flush round
const unsigned long CACHE_FLUSH_EVERY_MS = 15UL * 1000UL;        // flush round while backlog exists
const unsigned long CONFIG_ERROR_RETRY_MS = 5UL * 60UL * 1000UL; // after 401/403/404, wait before retrying
const unsigned long WIFI_CHECK_EVERY_MS  = 30UL * 1000UL;        // reconnect check
const char* NTP_SERVER_1 = "pool.ntp.org";
const char* NTP_SERVER_2 = "time.google.com";
const char* TZ_HARARE    = "CAT-2";               // Africa/Harare, UTC+2, no daylight saving

// ---------- Switch parts on and off while you build ----------
const bool USE_ULTRASONIC = true;
const bool USE_DHT        = true;
const bool USE_GPS        = false;  // no GPS module in the current hardware; set true if one is fitted
const bool USE_RAIN       = true;

// ---------- Pins ----------
const int PIN_TRIG    = 5;
const int PIN_ECHO    = 18;   // through 1k/2k divider (HC-SR04 ECHO is 5V)
const int PIN_DHT     = 4;
const int PIN_GPS_RX  = 16;   // ESP32 receives here (GPS TX goes to this pin)
const int PIN_GPS_TX  = 17;   // ESP32 sends here (GPS RX goes to this pin)
const int PIN_RAIN_AO = 34;
const int PIN_RAIN_DO = 35;
const int PIN_BUZZER  = 23;
const int PIN_G1      = 25;
const int PIN_G2      = 26;
const int PIN_AMBER   = 27;
const int PIN_RED     = 14;   // your one working red LED. Change to 13 if it is on D13

// ---------- Local alarm levels (match the dashboard's Watch and Danger lines) ----------
// distanceCm is the GAP between the sensor and the water surface, so a SMALLER
// gap means HIGHER water. On the 30 cm tank (water = 30 - gap):
//   NORMAL : gap > 10 cm                     (water below 20 cm)
//   WATCH  : gap <= 10 cm -> water >= 20 cm   clears to NORMAL as soon as gap > 10 cm
//   DANGER : gap <=  5 cm -> water >= 25 cm   drops to WATCH as soon as gap > 5 cm
// Going UP a level needs 2 readings in a row (same "2 consecutive" idea as the
// server), so one splash or bad echo cannot sound the alarm. Going DOWN needs
// only ONE reading past the line: the alarm stops on the very next sensor
// cycle (about 1 s). There is no hysteresis buffer, so exactly 10.0 cm stays
// WATCH and 10.1 cm is NORMAL. Water rippling right on a line can make the
// level switch back and forth; the 2-reading rule for going up limits that.
// The server still makes the official alert decision; this is the station's
// own local warning, and it keeps working when the network is down.
const float WATCH_GAP_CM    = 10.0;  // enter WATCH when gap <= this (dashboard Watch line)
const float WATCH_CLEAR_CM  = WATCH_GAP_CM;   // leave WATCH (to NORMAL) when gap > this (no buffer)
const float DANGER_GAP_CM   = 5.0;   // enter DANGER when gap <= this (dashboard Danger line)
const float DANGER_CLEAR_CM = DANGER_GAP_CM;  // leave DANGER (back to WATCH) when gap > this (no buffer)
const int   LEVEL_CONFIRM_READINGS = 2;  // readings in a row needed to go UP a level
const int RAIN_THRESHOLD = 2500;  // rain when AO drops below this. Set it between your dry and wet readings
const int RAIN_HYST      = 150;   // rain clears when reading rises this far above threshold

// ---------- Timing of the sensor sequence and output patterns ----------
const unsigned long SENSOR_CYCLE_MS = 1000;  // start a new sensor sequence every second
const int  ECHO_SAMPLES     = 5;             // ultrasonic pings per reading (median taken)
const int  ECHO_MIN_VALID   = 3;             // need at least 3 good echoes out of 5
const unsigned long PING_GAP_MS   = 60;      // HC-SR04 needs ~60 ms between pings (old echoes die out)
const unsigned long SENSOR_GAP_MS = 50;      // pause between different sensors
const unsigned long DHT_EVERY_MS  = 2000;    // DHT11 cannot be read faster than ~1-2 s
const unsigned long WATCH_BEEP_MS   = 200;   // WATCH: beep 200 ms, red LED 200 ms,
const unsigned long WATCH_PERIOD_MS = 2000;  //        then quiet until 2 s
const unsigned long DANGER_BEEP_MS  = 150;   // DANGER: beep 150 ms / red LED 150 ms, continuous
const unsigned long PING_GUARD_MS   = 35;    // a ping (max 30 ms) must finish before the next beep
const unsigned long CHIRP_MS       = 150;    // rain start: 3 chirps, 150 ms on / 150 ms off
const int           CHIRP_COUNT    = 3;
const unsigned long HEARTBEAT_MS   = 1000;   // green G1/G2 swap period

DHT dht(PIN_DHT, DHT11);
TinyGPSPlus gps;

// ---------- State ----------
float distanceCm = -1;           // last good median gap to the water (cm), -1 = no echo
enum AlarmLevel { LEVEL_NORMAL = 0, LEVEL_WATCH = 1, LEVEL_DANGER = 2 };
AlarmLevel localLevel = LEVEL_NORMAL;
int upHits = 0;                  // readings in a row above the current level
AlarmLevel upTarget = LEVEL_NORMAL;  // lowest level seen in that streak
unsigned long alarmStartMs = 0;  // so every pattern starts with a beep

int rainRaw = 0;
int rainThr = RAIN_THRESHOLD;
bool raining = false;
bool rainBeepActive = false;
unsigned long rainStartMs = 0;

float tempC = NAN;
float hum = NAN;

// Output state
bool buzzerIsOn = false;         // what the buzzer pin is doing right now
bool radioBusy  = false;         // true while an HTTP POST is in progress: loads forced off

// Sensor sequencer
enum SensorStep { STEP_IDLE, STEP_PING, STEP_DHT, STEP_RAIN };
SensorStep sensorStep = STEP_IDLE;
unsigned long tStepDue = 0, tCycle = 0, tDhtRead = 0;
int pingIndex = 0;
int echoValid = 0;
float echoBuf[ECHO_SAMPLES];

unsigned long tPrint = 0, tSend = 0;
bool firstSendDone = false;

// Reading ids (duplicate detection)
uint32_t readingSeq = 0;         // readings built since this power-up
const char* resetReason = "unknown";

// Offline cache state
bool cacheReady = false;
int cacheHead = 0;               // slot index of the oldest reading
int cacheCount = 0;              // readings waiting in flash
uint32_t bootId = 0;             // increases every power-up, stored in NVS
unsigned long tFlush = 0, tWifiCheck = 0, tConfigError = 0;
bool configError = false;        // last reply was 401/403/404: do not hammer the server
Preferences prefs;
const char* CACHE_FILE = "/backlog.bin";
const uint32_t SLOT_MAGIC = 0x4D474331;  // "MGC1"

struct SlotHeader {
  uint32_t magic;
  uint32_t epoch;     // UTC seconds when measured, 0 if clock was not synced yet
  uint32_t bootId;    // power-up the reading was taken in
  uint32_t uptimeMs;  // millis() when measured (used only if epoch == 0)
};
const int SLOT_JSON_BYTES = CACHE_SLOT_BYTES - (int)sizeof(SlotHeader);

// Result of one POST, grouped by what the station should do next.
enum SendResult { SENT, REJECTED, NETWORK_FAIL, CONFIG_FAIL };

// Forward declarations (Arduino usually generates these, listed for clarity)
bool clockSynced();
String isoTime(uint32_t epoch);

// ---------- Helpers ----------
int readAvg(int pin, int samples) {
  long sum = 0;
  for (int i = 0; i < samples; i++) {
    sum += analogRead(pin);
    delayMicroseconds(200);
  }
  return (int)(sum / samples);
}

// One HC-SR04 ping. Returns the gap to the water in cm, or -1 if no echo.
float readDistanceOnce() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(4);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long dur = pulseIn(PIN_ECHO, HIGH, 30000UL);  // 30 ms timeout
  if (dur == 0) return -1;
  return dur * 0.0343f / 2.0f;   // speed of sound 343 m/s, there and back
}

// Median of the valid echoes collected in echoBuf (simple sort, n <= 5).
float medianOf(float* v, int n) {
  for (int i = 0; i < n - 1; i++) {
    for (int j = i + 1; j < n; j++) {
      if (v[j] < v[i]) { float t = v[i]; v[i] = v[j]; v[j] = t; }
    }
  }
  return v[n / 2];
}

const char* resetReasonText(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "power_on";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_SW:       return "software";
    case ESP_RST_PANIC:    return "crash";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_EXT:      return "reset_button";
    case ESP_RST_DEEPSLEEP:return "deep_sleep";
    default:               return "unknown";
  }
}

// ---------- Sensor updates (called by the sequencer) ----------
const char* levelName(AlarmLevel l) {
  return l == LEVEL_DANGER ? "danger" : (l == LEVEL_WATCH ? "watch" : "normal");
}

void setLevel(AlarmLevel l) {
  if (l == localLevel) return;
  Serial.printf("LEVEL : %s -> %s (gap %.1f cm, water %.1f cm)\n", levelName(localLevel), levelName(l),
                distanceCm, SENSOR_HEIGHT_CM - distanceCm);
  localLevel = l;
  alarmStartMs = millis();       // new pattern starts with a beep
  if (l != LEVEL_NORMAL) rainBeepActive = false;  // alarm has priority over the rain chirp
}

// Called after all 5 pings: decide the local alarm level from the median gap.
void finishWaterReading() {
  if (echoValid < ECHO_MIN_VALID) {
    distanceCm = -1;   // too few echoes: report "no echo", keep the current level
    return;
  }
  distanceCm = medianOf(echoBuf, echoValid);

  // Level this reading points to on the way UP (entry lines).
  AlarmLevel target = LEVEL_NORMAL;
  if (distanceCm <= DANGER_GAP_CM)     target = LEVEL_DANGER;
  else if (distanceCm <= WATCH_GAP_CM) target = LEVEL_WATCH;

  if (target > localLevel) {
    // Going up: needs LEVEL_CONFIRM_READINGS in a row. If the streak mixes
    // watch and danger readings, go to the lower of them (both confirmed it).
    upTarget = (upHits == 0 || target < upTarget) ? target : upTarget;
    upHits++;
    if (upHits >= LEVEL_CONFIRM_READINGS) { setLevel(upTarget); upHits = 0; }
    return;
  }
  upHits = 0;

  // Going down: ONE reading past the line is enough. Strict ">" so a gap of
  // exactly 10.0 (or 5.0) keeps the level. setLevel() changes localLevel now,
  // so updateOutputs() stops the buzzer pattern in this same loop.
  if (localLevel == LEVEL_DANGER && distanceCm > DANGER_CLEAR_CM) {
    setLevel(distanceCm > WATCH_CLEAR_CM ? LEVEL_NORMAL : LEVEL_WATCH);
  } else if (localLevel == LEVEL_WATCH && distanceCm > WATCH_CLEAR_CM) {
    setLevel(LEVEL_NORMAL);
  }
}

void updateRain() {
  if (!USE_RAIN) return;
  rainRaw = readAvg(PIN_RAIN_AO, 16);
  // Wet pad gives a LOWER reading. Higher threshold = more sensitive.
  if (!raining && rainRaw < rainThr) {
    raining = true;
    rainBeepActive = (localLevel == LEVEL_NORMAL);  // chirp only if no water alarm is sounding
    rainStartMs = millis();
  } else if (raining && rainRaw > rainThr + RAIN_HYST) {
    raining = false;
  }
}

void updateDht() {
  if (!USE_DHT) return;
  hum = dht.readHumidity();
  tempC = dht.readTemperature();
}

// ---------- Alarm patterns ----------
// Where are we in the current pattern? Sets buzz / red for this moment and
// returns how many ms until the buzzer next switches ON (0 = it is on now).
unsigned long alarmPattern(unsigned long now, bool& buzz, bool& red) {
  buzz = false; red = false;
  if (localLevel == LEVEL_NORMAL) return 0xFFFFFFFFUL;  // never beeps
  unsigned long t = now - alarmStartMs;
  if (localLevel == LEVEL_WATCH) {
    unsigned long ph = t % WATCH_PERIOD_MS;           // 0-200 beep, 200-400 LED, 400-2000 quiet
    if (ph < WATCH_BEEP_MS)          { buzz = true; return 0; }
    if (ph < 2 * WATCH_BEEP_MS)        red = true;
    return WATCH_PERIOD_MS - ph;
  }
  unsigned long ph = t % (2 * DANGER_BEEP_MS);         // DANGER: 0-150 beep, 150-300 LED
  if (ph < DANGER_BEEP_MS) { buzz = true; return 0; }
  red = true;
  return 2 * DANGER_BEEP_MS - ph;
}

// Rain chirp: 3 x (150 ms on, 150 ms off). Returns ms until the next chirp starts.
unsigned long rainChirp(unsigned long now, bool& buzz) {
  buzz = false;
  if (!rainBeepActive) return 0xFFFFFFFFUL;
  unsigned long t = now - rainStartMs;
  if (t >= (unsigned long)CHIRP_COUNT * 2 * CHIRP_MS) return 0xFFFFFFFFUL;  // finished
  unsigned long ph = t % (2 * CHIRP_MS);
  if (ph < CHIRP_MS) { buzz = true; return 0; }
  return 2 * CHIRP_MS - ph;
}

// True when the buzzer is off and will stay off long enough for one ping/DHT read.
bool quietForSensor(unsigned long now) {
  bool b, r;
  unsigned long a = alarmPattern(now, b, r);
  unsigned long c = rainChirp(now, b);
  return !buzzerIsOn && a >= PING_GUARD_MS && c >= PING_GUARD_MS;
}

// Non-blocking sensor sequence: ultrasonic x5 -> DHT11 -> rain, one step per call.
// A ping or DHT read only starts while the buzzer is OFF, so the sensor never
// draws current at the same moment as the buzzer (the step just waits a few ms
// for the buzzer's off-phase).
void runSensorSequence(unsigned long now) {
  switch (sensorStep) {
    case STEP_IDLE:
      if (now - tCycle >= SENSOR_CYCLE_MS) {
        tCycle = now;
        pingIndex = 0;
        echoValid = 0;
        sensorStep = USE_ULTRASONIC ? STEP_PING : STEP_DHT;
        tStepDue = now;
      }
      break;

    case STEP_PING:
      if ((long)(now - tStepDue) < 0 || !quietForSensor(now)) break;   // wait for the gap and a quiet moment
      {
        float d = readDistanceOnce();
        if (d >= 2.0 && d <= 400.0) echoBuf[echoValid++] = d;  // HC-SR04 range 2-400 cm
      }
      pingIndex++;
      if (pingIndex >= ECHO_SAMPLES) {
        finishWaterReading();
        sensorStep = STEP_DHT;
        tStepDue = millis() + SENSOR_GAP_MS;
      } else {
        tStepDue = millis() + PING_GAP_MS;
      }
      break;

    case STEP_DHT:
      if ((long)(now - tStepDue) < 0 || !quietForSensor(now)) break;
      if (USE_DHT && (tDhtRead == 0 || now - tDhtRead >= DHT_EVERY_MS)) {
        tDhtRead = now;
        updateDht();
      }
      sensorStep = STEP_RAIN;
      tStepDue = millis() + SENSOR_GAP_MS;
      break;

    case STEP_RAIN:
      if ((long)(now - tStepDue) < 0) break;
      updateRain();
      sensorStep = STEP_IDLE;
      break;
  }
}

// ---------- Outputs (LEDs + buzzer) ----------
// Called every loop. Works out what each output WANTS, then applies the power
// rules so the heavy loads never overlap.
void updateOutputs(unsigned long now) {
  if (radioBusy) return;   // outputs were switched off for the WiFi transmit

  bool buzz = false, red = false, amber = raining, g1 = false, g2 = false;

  bool alarmBuzz = false;
  alarmPattern(now, alarmBuzz, red);   // WATCH slow / DANGER fast, buzzer and LED alternate
  if (localLevel == LEVEL_NORMAL) {
    // Normal: one green at a time, swapping every second (heartbeat).
    if ((now / HEARTBEAT_MS) % 2 == 0) g1 = true;
    else                               g2 = true;
  }

  bool chirpBuzz = false;
  if (rainBeepActive) {
    if (localLevel != LEVEL_NORMAL) rainBeepActive = false;  // never overlap an alarm pattern
    else {
      rainChirp(now, chirpBuzz);
      if (now - rainStartMs >= (unsigned long)CHIRP_COUNT * 2 * CHIRP_MS) rainBeepActive = false;
    }
  }
  buzz = alarmBuzz || chirpBuzz;

  // Power rule: when the buzzer sounds, the red and amber LEDs are off.
  if (buzz) { red = false; amber = false; }

  digitalWrite(PIN_G1, g1 ? HIGH : LOW);
  digitalWrite(PIN_G2, g2 ? HIGH : LOW);
  digitalWrite(PIN_AMBER, amber ? HIGH : LOW);
  digitalWrite(PIN_RED, red ? HIGH : LOW);
  digitalWrite(PIN_BUZZER, buzz ? HIGH : LOW);
  buzzerIsOn = buzz;
}

// Before WiFi transmits: switch the heavy loads off. The green heartbeat LED is
// left as it is (one LED, a few mA) so you can see the board is alive.
void loadsOffForRadio() {
  radioBusy = true;
  digitalWrite(PIN_BUZZER, LOW);
  digitalWrite(PIN_RED, LOW);
  digitalWrite(PIN_AMBER, LOW);
  buzzerIsOn = false;
}

// After WiFi has finished: let updateOutputs() restore the normal pattern.
void loadsBackAfterRadio() {
  radioBusy = false;
  updateOutputs(millis());
}

void printReport() {
  Serial.println("-------------------------------");
  Serial.printf("Station running, uptime %lu s\n", millis() / 1000);
  if (USE_WIFI) {
    Serial.printf("Net   : WiFi %s  clock %s  BACKLOG %d/%d\n",
                  WiFi.status() == WL_CONNECTED ? "up" : "DOWN",
                  clockSynced() ? isoTime((uint32_t)time(nullptr)).c_str() : "not synced",
                  cacheCount, CACHE_MAX_READINGS);
  }

  if (USE_ULTRASONIC) {
    if (distanceCm < 0) {
      Serial.println("Water : NO ECHO (fewer than 3 of 5 pings answered: check HC-SR04 5V, divider, Trig/Echo)");
    } else {
      Serial.printf("Water : gap %.1f cm, level %.1f cm  %s\n", distanceCm, SENSOR_HEIGHT_CM - distanceCm,
                    localLevel == LEVEL_DANGER ? "** DANGER **" : (localLevel == LEVEL_WATCH ? "* WATCH *" : "normal"));
    }
  }

  if (USE_RAIN) {
    Serial.printf("Rain  : AO=%d  threshold=%d  DO=%d  %s\n",
                  rainRaw, rainThr, digitalRead(PIN_RAIN_DO), raining ? "RAINING" : "dry");
  }

  if (USE_DHT) {
    if (isnan(tempC) || isnan(hum)) {
      Serial.println("DHT11 : read failed (check wiring and the 4.7-10k pull-up)");
    } else {
      Serial.printf("DHT11 : %.1f C  %.0f %%RH\n", tempC, hum);
    }
  }

  if (USE_GPS) {
    if (gps.charsProcessed() < 10) {
      Serial.println("GPS   : no data (check TX/RX wires and 3V3)");
    } else if (!gps.location.isValid()) {
      int sats = gps.satellites.isValid() ? (int)gps.satellites.value() : 0;
      Serial.printf("GPS   : searching, sats=%d (go outside, first fix can take minutes)\n", sats);
    } else {
      Serial.printf("GPS   : %.6f, %.6f  sats=%d  alt=%.0f m\n",
                    gps.location.lat(), gps.location.lng(),
                    (int)gps.satellites.value(), gps.altitude.meters());
    }
  }
}

// ---------- Clock (NTP) ----------
bool clockSynced() {
  return time(nullptr) > 1700000000;  // any time after Nov 2023 means NTP has answered
}

// ISO-8601 in Harare time, e.g. 2026-11-15T06:47:00+02:00
String isoTime(uint32_t epoch) {
  time_t t = (time_t)epoch;
  struct tm lt;
  localtime_r(&t, &lt);
  char buf[32];
  strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%S+02:00", &lt);
  return String(buf);
}

// ---------- WiFi ----------
void connectWifi() {
  if (!USE_WIFI) return;
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  WiFi.setTxPower(WIFI_POWER_15dBm);  // smaller current spikes, avoids brownout resets on USB power
  Serial.print("WiFi  : connecting");
  for (int i = 0; i < 20 && WiFi.status() != WL_CONNECTED; i++) { delay(500); Serial.print("."); }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print(" connected, IP ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println(" failed, will retry later (readings are cached meanwhile)");
  }
}

// Non-blocking: asks the radio to reconnect, never waits in a loop.
void checkWifi() {
  if (!USE_WIFI) return;
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi  : not connected, reconnecting");
    WiFi.reconnect();
  }
}

// ---------- Offline cache (ring buffer in LittleFS) ----------
void saveCacheMeta() {
  prefs.putInt("head", cacheHead);
  prefs.putInt("count", cacheCount);
}

void initCache() {
  prefs.begin("mgcache", false);
  bootId = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", bootId);

  if (!LittleFS.begin(true)) {  // true = format the partition the first time
    Serial.println("CACHE : LittleFS failed to mount, offline cache disabled");
    return;
  }
  const size_t wanted = (size_t)CACHE_MAX_READINGS * CACHE_SLOT_BYTES;
  File f = LittleFS.open(CACHE_FILE, "r");
  size_t have = f ? f.size() : 0;
  if (f) f.close();
  if (have != wanted) {
    // First run, or the cache size was changed: create an empty file of fixed size.
    Serial.printf("CACHE : creating %s (%u readings x %u bytes)\n",
                  CACHE_FILE, (unsigned)CACHE_MAX_READINGS, (unsigned)CACHE_SLOT_BYTES);
    f = LittleFS.open(CACHE_FILE, "w");
    if (!f) { Serial.println("CACHE : cannot create file, offline cache disabled"); return; }
    uint8_t zeros[64] = {0};
    for (size_t done = 0; done < wanted; done += sizeof(zeros)) f.write(zeros, sizeof(zeros));
    f.close();
    cacheHead = 0;
    cacheCount = 0;
    saveCacheMeta();
  } else {
    cacheHead = prefs.getInt("head", 0);
    cacheCount = prefs.getInt("count", 0);
    if (cacheHead < 0 || cacheHead >= CACHE_MAX_READINGS || cacheCount < 0 || cacheCount > CACHE_MAX_READINGS) {
      cacheHead = 0;
      cacheCount = 0;
      saveCacheMeta();
    }
  }
  cacheReady = true;
  Serial.printf("BACKLOG %d (readings waiting in flash from earlier)\n", cacheCount);
}

bool writeSlot(int index, const SlotHeader& h, const String& json) {
  File f = LittleFS.open(CACHE_FILE, "r+");
  if (!f) return false;
  uint8_t buf[CACHE_SLOT_BYTES];
  memset(buf, 0, sizeof(buf));
  memcpy(buf, &h, sizeof(h));
  memcpy(buf + sizeof(h), json.c_str(), json.length());  // length checked by caller
  bool ok = f.seek((size_t)index * CACHE_SLOT_BYTES) && f.write(buf, sizeof(buf)) == sizeof(buf);
  f.close();
  return ok;
}

bool readSlot(int index, SlotHeader& h, String& json) {
  File f = LittleFS.open(CACHE_FILE, "r");
  if (!f) return false;
  uint8_t buf[CACHE_SLOT_BYTES];
  bool ok = f.seek((size_t)index * CACHE_SLOT_BYTES) && f.read(buf, sizeof(buf)) == sizeof(buf);
  f.close();
  if (!ok) return false;
  memcpy(&h, buf, sizeof(h));
  buf[CACHE_SLOT_BYTES - 1] = 0;
  json = String((const char*)(buf + sizeof(h)));
  return h.magic == SLOT_MAGIC;
}

// Saves one reading (JSON without recorded_at) plus when it was measured.
void cacheReading(const String& json, uint32_t epoch, uint32_t uptimeMs) {
  if (!cacheReady) { Serial.println("CACHE : not available, reading lost"); return; }
  if ((int)json.length() >= SLOT_JSON_BYTES) { Serial.println("CACHE : reading too large, not cached"); return; }
  if (cacheCount == CACHE_MAX_READINGS) {
    // Full: overwrite the oldest reading.
    cacheHead = (cacheHead + 1) % CACHE_MAX_READINGS;
    cacheCount--;
    Serial.println("CACHE : full, oldest reading dropped");
  }
  int tail = (cacheHead + cacheCount) % CACHE_MAX_READINGS;
  SlotHeader h = {SLOT_MAGIC, epoch, bootId, uptimeMs};
  if (!writeSlot(tail, h, json)) { Serial.println("CACHE : flash write failed, reading lost"); return; }
  cacheCount++;
  saveCacheMeta();
  Serial.printf("CACHED 1, BACKLOG %d\n", cacheCount);
}

void dropOldest() {
  cacheHead = (cacheHead + 1) % CACHE_MAX_READINGS;
  cacheCount--;
  saveCacheMeta();
}

// ---------- MuzaGuard upload ----------
// Builds the reading from the current sensor values (no recorded_at; added at send time).
// Each call is a NEW reading and gets the next client_seq.
String buildPayload() {
  bool waterValid = USE_ULTRASONIC && distanceCm >= 0;
  bool dhtValid   = USE_DHT && !isnan(tempC) && !isnan(hum);
  bool gpsFix     = USE_GPS && gps.location.isValid() && gps.location.age() < 10000 &&
                    !(gps.location.lat() == 0.0 && gps.location.lng() == 0.0);
  bool buzzerOn   = localLevel != LEVEL_NORMAL || rainBeepActive;

  String j = "{";
  j += "\"device_id\":\"" + String(DEVICE_ID) + "\"";
  if (waterValid) {
    float level = SENSOR_HEIGHT_CM - distanceCm;
    if (level < 0) level = 0;
    j += ",\"water_level_cm\":" + String(level, 1);
  }
  if (dhtValid) {
    j += ",\"temperature_c\":" + String(tempC, 1);
    j += ",\"humidity_pct\":" + String(hum, 1);
  }
  if (gpsFix) {
    j += ",\"location\":{\"lat\":" + String(gps.location.lat(), 6) +
         ",\"lng\":" + String(gps.location.lng(), 6) + "}";
  }
  j += ",\"data_quality_flags\":{";
  j += "\"water_level_valid\":" + String(waterValid ? "true" : "false");
  j += ",\"rainfall_valid\":false";   // this rain sensor detects wet/dry, it cannot measure mm
  j += ",\"dht_valid\":" + String(dhtValid ? "true" : "false");
  j += ",\"gps_fix\":" + String(gpsFix ? "true" : "false");
  j += ",\"gps_fix_stale\":false";
  if (gps.satellites.isValid()) j += ",\"satellites\":" + String((int)gps.satellites.value());
  j += ",\"rain_detected\":" + String(raining ? "true" : "false");
  j += ",\"buzzer_active\":" + String(buzzerOn ? "true" : "false");
  j += ",\"local_level\":\"" + String(levelName(localLevel)) + "\"";   // normal / watch / danger
  // Stable id fixed at measurement time; a resent copy keeps the same id (duplicate detection).
  readingSeq++;
  j += ",\"client_seq\":\"" + String(bootId) + "-" + String(readingSeq) + "\"";
  j += ",\"boot_id\":" + String(bootId);
  j += ",\"seq\":" + String(readingSeq);
  j += ",\"reset_reason\":\"" + String(resetReason) + "\"";
  j += "}}";
  return j;
}

// Adds "recorded_at" (and a "cached" flag for backlog readings) to the front of the JSON.
String withTimestamp(const String& json, uint32_t epoch, bool fromCache) {
  String extra = "\"recorded_at\":\"" + isoTime(epoch) + "\",";
  String out = "{" + extra + json.substring(1);
  if (fromCache) {
    // Mark it inside data_quality_flags so the dashboard data shows it arrived late.
    int k = out.indexOf("\"data_quality_flags\":{");
    if (k >= 0) {
      int at = k + strlen("\"data_quality_flags\":{");
      out = out.substring(0, at) + "\"cached\":true," + out.substring(at);
    }
  }
  return out;
}

SendResult postReading(const String& body) {
  HTTPClient http;
  WiFiClientSecure secure;
  WiFiClient plain;
  bool https = String(API_URL).startsWith("https");
  if (https) {
    secure.setInsecure();   // skips certificate check (same as the MuzaGuard firmware)
    http.begin(secure, API_URL);
  } else {
    http.begin(plain, API_URL);
  }
  http.setConnectTimeout(5000);
  http.setTimeout(8000);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-API-Key", DEVICE_KEY);
  if (strlen(NODE_KEY) > 0) http.addHeader("X-Node-Key", NODE_KEY);

  // Power rule 3: buzzer, red and amber OFF while the radio transmits.
  loadsOffForRadio();
  int code = http.POST(body);
  SendResult r;
  if (code == 201 || code == 200) {
    r = SENT;
  } else if (code == 400) {
    // The server read the reading and refused it; resending the same data cannot help.
    Serial.println("API   : 400 bad data: " + http.getString());
    r = REJECTED;
  } else if (code == 401) {
    Serial.println("API   : 401 wrong or missing DEVICE_KEY (reading kept)");
    r = CONFIG_FAIL;
  } else if (code == 403) {
    Serial.println("API   : 403 this station needs its NODE_KEY (reading kept)");
    r = CONFIG_FAIL;
  } else if (code == 404) {
    Serial.println("API   : 404 check API_URL (reading kept)");
    r = CONFIG_FAIL;
  } else if (code < 0) {
    Serial.printf("API   : could not reach server (%s)\n", http.errorToString(code).c_str());
    r = NETWORK_FAIL;
  } else {
    // 5xx, 408, 429 and anything unexpected: treat as temporary.
    Serial.printf("API   : reply %d %s\n", code, http.getString().c_str());
    r = NETWORK_FAIL;
  }
  http.end();
  loadsBackAfterRadio();

  if (r == CONFIG_FAIL) { configError = true; tConfigError = millis(); }
  else if (r == SENT || r == REJECTED) configError = false;
  return r;
}

bool serverPaused() {
  return configError && millis() - tConfigError < CONFIG_ERROR_RETRY_MS;
}

// Live reading: send now if possible, otherwise keep it in flash.
void sendToMuzaGuard() {
  if (!USE_WIFI) return;
  uint32_t epoch = clockSynced() ? (uint32_t)time(nullptr) : 0;
  uint32_t upMs = millis();
  String j = buildPayload();

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("API   : WiFi not connected, caching reading");
    cacheReading(j, epoch, upMs);
    return;
  }
  if (serverPaused()) {
    Serial.println("API   : waiting after a key/URL error, caching reading");
    cacheReading(j, epoch, upMs);
    return;
  }
  if (epoch == 0) {
    // Without a clock the server would stamp arrival time, which is correct for a
    // live reading. Send it as before.
    Serial.println("API   : clock not synced yet, sending without recorded_at");
  }
  String body = epoch ? withTimestamp(j, epoch, false) : j;
  Serial.println("API   : sending " + body);
  SendResult r = postReading(body);
  if (r == SENT) {
    Serial.println("API   : saved (201)");
    if (cacheCount > 0) { Serial.printf("BACKLOG %d, sending oldest first\n", cacheCount); tFlush = 0; }
  } else if (r == NETWORK_FAIL || r == CONFIG_FAIL) {
    cacheReading(j, epoch, upMs);
  }
}

// Sends up to CACHE_FLUSH_BATCH backlog readings, oldest first. Stops at the first failure.
void flushBacklog() {
  if (!USE_WIFI || !cacheReady || cacheCount == 0) return;
  if (WiFi.status() != WL_CONNECTED || serverPaused()) return;

  int sent = 0, dropped = 0;
  bool ok = true;
  while (cacheCount > 0 && sent + dropped < CACHE_FLUSH_BATCH) {
    SlotHeader h;
    String json;
    if (!readSlot(cacheHead, h, json)) {
      Serial.println("CACHE : unreadable slot skipped");
      dropOldest(); dropped++;
      continue;
    }
    uint32_t epoch = h.epoch;
    if (epoch == 0) {
      // Measured before NTP synced. Its time can be worked out only if the board has not
      // restarted since (same bootId) and the clock is now synced.
      if (h.bootId == bootId && clockSynced()) {
        epoch = (uint32_t)time(nullptr) - (millis() - h.uptimeMs) / 1000UL;
      } else if (h.bootId == bootId) {
        break;  // wait for NTP, try again next round
      } else {
        // Without a time the server would file it as "now" and could fake a rising trend.
        Serial.println("CACHE : reading from before a restart has no time, dropped");
        dropOldest(); dropped++;
        continue;
      }
    }
    SendResult r = postReading(withTimestamp(json, epoch, true));
    if (r == SENT) {
      dropOldest(); sent++;
    } else if (r == REJECTED) {
      dropOldest(); dropped++;
    } else {
      ok = false;  // network or key/URL problem: keep it and stop this round
      break;
    }
  }
  if (sent || dropped) Serial.printf("FLUSHED %d, DROPPED %d, BACKLOG %d\n", sent, dropped, cacheCount);
  if (!ok) Serial.printf("CACHE : flush paused, BACKLOG %d\n", cacheCount);
}

// Start-up self-test: each output on by itself for 200 ms, never two at once.
void selfTest() {
  const int outs[]  = {PIN_G1, PIN_G2, PIN_AMBER, PIN_RED, PIN_BUZZER};
  const char* names[] = {"green 1", "green 2", "amber", "red", "buzzer"};
  for (int i = 0; i < 5; i++) {
    Serial.printf("Test  : %s\n", names[i]);
    digitalWrite(outs[i], HIGH);
    delay(i == 4 ? 150 : 200);
    digitalWrite(outs[i], LOW);
    delay(100);
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);

  const int outs[] = {PIN_BUZZER, PIN_G1, PIN_G2, PIN_AMBER, PIN_RED, PIN_TRIG};
  for (int i = 0; i < 6; i++) {
    pinMode(outs[i], OUTPUT);
    digitalWrite(outs[i], LOW);
  }
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_RAIN_DO, INPUT);

  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  dht.begin();
  if (USE_GPS) {
    Serial2.setRxBufferSize(1024);
    Serial2.begin(9600, SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);
  }

  resetReason = resetReasonText(esp_reset_reason());
  Serial.println();
  Serial.println("Flood station starting...");
  Serial.printf("Last reset: %s%s\n", resetReason,
                strcmp(resetReason, "brownout") == 0 ? "  <-- POWER DIP: check capacitor, resistors, cable" : "");
  selfTest();
  initCache();   // also loads bootId from NVS
  Serial.printf("Boot id %lu, send every %lu s, tank %.0f cm\n",
                (unsigned long)bootId, SEND_EVERY_MS / 1000UL, SENSOR_HEIGHT_CM);
  Serial.printf("Levels: WATCH gap <= %.0f cm (water >= %.0f), DANGER gap <= %.0f cm (water >= %.0f)\n",
                WATCH_GAP_CM, SENSOR_HEIGHT_CM - WATCH_GAP_CM, DANGER_GAP_CM, SENSOR_HEIGHT_CM - DANGER_GAP_CM);
  Serial.printf("Clear : WATCH off when gap > %.0f cm, DANGER -> WATCH when gap > %.0f cm (1 reading)\n",
                WATCH_CLEAR_CM, DANGER_CLEAR_CM);
  configTzTime(TZ_HARARE, NTP_SERVER_1, NTP_SERVER_2);  // syncs in the background once WiFi is up
  connectWifi();   // all outputs are still off here, so joining WiFi has the supply to itself
}

void loop() {
  unsigned long now = millis();

  if (USE_GPS) {
    while (Serial2.available()) gps.encode(Serial2.read());
  }

  runSensorSequence(now);   // one small step per loop: pings, DHT, rain in turn
  if (now - tPrint >= 2000) { tPrint = now; printReport(); }

  // Network jobs. Each POST switches buzzer/red/amber off while it runs.
  if ((!firstSendDone && now > 15000) || (firstSendDone && now - tSend >= SEND_EVERY_MS)) {
    tSend = now; firstSendDone = true; sendToMuzaGuard();
  }
  if (now - tWifiCheck >= WIFI_CHECK_EVERY_MS) { tWifiCheck = now; checkWifi(); }
  if (cacheCount > 0 && (tFlush == 0 || now - tFlush >= CACHE_FLUSH_EVERY_MS)) {
    tFlush = now == 0 ? 1 : now;
    flushBacklog();
  }

  updateOutputs(millis());
}

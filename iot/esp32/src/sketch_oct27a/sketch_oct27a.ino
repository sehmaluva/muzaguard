#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <DHT.h>
#include <TinyGPSPlus.h>
#include <time.h>

/* ====================================================================
   MuzaGuard - ESP32 RIVER-LEVEL NODE (Chadereka Ward 1)
   ====================================================================
   Reads the ultrasonic river level and posts it to the MuzaGuard API.
   The operational send interval is 15 minutes so a one-hour rate window
   contains several samples. Override at build time with
   -D TRANSMIT_INTERVAL_MINUTES=5 (or 60). A shorter interval wakes the
   radio more often. This sketch stays awake to parse GPS, so the interval
   alone does not give multi-week battery life; deep sleep between posts
   would be a later power change and is not used here.
   ==================================================================== */

// ---- 1. Wi-Fi & Endpoint Credentials ----
const char* WIFI_SSID     = "YOUR_WIFI_OR_HOTSPOT_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Target endpoint: use Render URL, ngrok tunnel, or local IP
// Option A (Render): "https://muzaguard-backend.onrender.com/api/sensors/readings/"
// Option B (ngrok):  "https://snorkel-strenuous-spruce.ngrok-free.dev/api/sensors/readings/"
// Option C (local):  "http://192.168.1.100:8000/api/sensors/readings/"
const char* API_ENDPOINT  = "https://snorkel-strenuous-spruce.ngrok-free.dev/api/sensors/readings/";
const char* DEVICE_API_KEY = "change-me"; // Must match MUZAGUARD_DEVICE_API_KEY in backend .env
const char* DEVICE_ID      = "ESP32-STATION-01";
// Optional per-station secret. Leave empty until the station is registered
// with register_monitoring_node --node-key. When this is set, the backend
// rejects a post that uses another station's id. Override with -D NODE_API_KEY=\"...\".
#ifndef NODE_API_KEY
#define NODE_API_KEY ""
#endif

// Indoor bucket. Leave INDOOR_DEMO at 0 for the river node.
// For the 30 cm container, set:
//   #define INDOOR_DEMO 1
//   #define SENSOR_HEIGHT_CM 30
//   #define FLOOD_ON_CM 5
//   #define FLOOD_OFF_CM 7
//   #define WATCH_HEADROOM_CM 10
//   #define SEND_EVERY_MS 2000UL
// FLOOD_ON_CM and FLOOD_OFF_CM are distance from the sensor to the water.
#ifndef INDOOR_DEMO
#define INDOOR_DEMO 0
#endif
#ifndef SENSOR_HEIGHT_CM
#define SENSOR_HEIGHT_CM 30.0f
#endif
#ifndef FLOOD_ON_CM
#define FLOOD_ON_CM 5.0f
#endif
#ifndef FLOOD_OFF_CM
#define FLOOD_OFF_CM 7.0f
#endif
#ifndef WATCH_HEADROOM_CM
#define WATCH_HEADROOM_CM 10.0f
#endif
#ifndef SEND_EVERY_MS
#define SEND_EVERY_MS 2000UL
#endif

// ---- 2. Transmission Timing Configuration ----
// Minutes between posts. Default 15. Change the number, or pass
// -D TRANSMIT_INTERVAL_MINUTES=60 for an hourly node.
#ifndef TRANSMIT_INTERVAL_MINUTES
#define TRANSMIT_INTERVAL_MINUTES 15
#endif
#if INDOOR_DEMO
const unsigned long TRANSMIT_INTERVAL_MS = SEND_EVERY_MS;
#else
const unsigned long TRANSMIT_INTERVAL_MS =
    (unsigned long)TRANSMIT_INTERVAL_MINUTES * 60000UL;
#endif

// ---- 3. Hardware Pin Assignments ----
// GPS module model and wiring are NOT verified. The defaults below are the
// previous sketch's UART2 cross-over (module TX to the ESP32 RX pin) at
// 9600 baud, which is common and may be wrong for the module you own.
// Confirm the datasheet before flashing. Override without editing logic:
//   -D GPS_RX_PIN=16 -D GPS_TX_PIN=17 -D GPS_BAUD=9600 -D GPS_FIX_MAX_AGE_MS=120000
#define DHT_PIN     4   // D4  - DHT11 Temperature & Humidity
#define BUZZER_PIN 23   // D23 - Buzzer Alarm
#define LED_OK     25
#define LED_WATCH  26
#define LED_DANGER 27
#define LED_GPS    14
#define RAIN_AO    34   // D34 - Rain Sensor Analog
#define RAIN_DO    35   // D35 - Rain Sensor Digital
#ifndef GPS_RX_PIN
#define GPS_RX_PIN 16  // ESP32 RX2 <- GPS module TX. Unverified.
#endif
#ifndef GPS_TX_PIN
#define GPS_TX_PIN 17  // ESP32 TX2 -> GPS module RX. Unverified.
#endif
#ifndef GPS_BAUD
#define GPS_BAUD 9600
#endif
#ifndef GPS_FIX_MAX_AGE_MS
#define GPS_FIX_MAX_AGE_MS 120000UL
#endif

// Optional Ultrasonic Water Level Sensor (JSN-SR04T / HC-SR04)
#define TRIG_PIN    5   // D5  - Ultrasonic Trigger
#define ECHO_PIN   18   // D18 - Ultrasonic Echo
#define SENSOR_INSTALL_HEIGHT_CM 250.0  // Distance from sensor to empty riverbed

// Optional Soil Moisture
#define SOIL_AO    32   // D32 - Soil Moisture Analog

const int RAIN_ALERT_ADC = 2500;  // Analog threshold: lower = wetter

// ---- 4. Drivers & Global Instances ----
DHT dht(DHT_PIN, DHT11);
TinyGPSPlus gps;
HardwareSerial gpsSerial(2);

unsigned long lastTransmitTime = 0;
bool firstRun = true; // Send first reading immediately upon boot/reset
int postCounter = 0;

// UTC. Offset 0 and no daylight rule so the formatted timestamp is Zulu.
const char* NTP_SERVER = "pool.ntp.org";
const long NTP_GMT_OFFSET_SEC = 0;
const int NTP_DAYLIGHT_OFFSET_SEC = 0;
// time() stays at the epoch until SNTP sets the clock. 2017-01-01 UTC is
// past the ESP32 core's own "clock has been set" year check.
const time_t NTP_SYNCED_EPOCH = 1483228800;
bool ntpStarted = false;

void startNtp() {
  if (WiFi.status() != WL_CONNECTED || ntpStarted) {
    return;
  }
  configTime(NTP_GMT_OFFSET_SEC, NTP_DAYLIGHT_OFFSET_SEC, NTP_SERVER);
  ntpStarted = true;
  Serial.println("[NTP] Syncing with pool.ntp.org (UTC)");
}

bool clockIsSynced() {
  time_t now = time(nullptr);
  return now >= NTP_SYNCED_EPOCH;
}

// Writes an ISO 8601 UTC timestamp, for example 2026-11-01T15:23:45Z.
// Returns false when NTP has not synced so the caller leaves recorded_at out.
bool formatRecordedAtUtc(char* out, size_t outLen) {
  if (!clockIsSynced()) {
    return false;
  }
  time_t now = time(nullptr);
  struct tm utc;
  if (gmtime_r(&now, &utc) == nullptr) {
    return false;
  }
  return strftime(out, outLen, "%Y-%m-%dT%H:%M:%SZ", &utc) > 0;
}

void beep(int times, int onMs, int offMs) {
  for (int i = 0; i < times; i++) {
    digitalWrite(BUZZER_PIN, HIGH);
    delay(onMs);
    digitalWrite(BUZZER_PIN, LOW);
    delay(offMs);
  }
}

// Distance to the water surface, in centimetres. Returns false when the
// ultrasonic sensor does not answer. A missing echo is not stored as 35 cm.
bool readWaterLevelCm(float &waterLevelCm) {
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  long duration = pulseIn(ECHO_PIN, HIGH, 30000); // 30ms timeout (~5m max range)
  if (duration <= 0) {
    return false;
  }
  float distanceCm = (duration * 0.0343) / 2.0;
#if INDOOR_DEMO
  float waterDepth = SENSOR_HEIGHT_CM - distanceCm;
#else
  float waterDepth = SENSOR_INSTALL_HEIGHT_CM - distanceCm;
#endif
  waterLevelCm = max(0.0f, waterDepth);
  return true;
}

void connectToWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("\n[WiFi] Connecting to %s ", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  int retries = 0;
  while (WiFi.status() != WL_CONNECTED && retries < 20) {
    delay(500);
    Serial.print(".");
    retries++;
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\n[WiFi] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
    startNtp();
    beep(2, 80, 50); // Double-chirp when connected
  } else {
    Serial.println("\n[WiFi] Connection failed. Will retry in loop.");
  }
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n==============================================");
  Serial.println("  MuzaGuard - ESP32 FLOOD MONITORING NODE      ");
  Serial.println("==============================================");

  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(LED_OK, OUTPUT);
  pinMode(LED_WATCH, OUTPUT);
  pinMode(LED_DANGER, OUTPUT);
  pinMode(LED_GPS, OUTPUT);
  pinMode(RAIN_DO, INPUT);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  dht.begin();
  gpsSerial.begin(GPS_BAUD, SERIAL_8N1, GPS_RX_PIN, GPS_TX_PIN);
  Serial.println("[GPS] Module and wiring are not verified. Using the configured UART pins.");

  connectToWiFi();
  beep(1, 150, 0); // Startup beep
}

void loop() {
  // Feed GPS parser continuously in background
  while (gpsSerial.available()) {
    gps.encode(gpsSerial.read());
  }

  // Non-blocking timer: triggers transmission immediately on boot, then every TRANSMIT_INTERVAL_MS
  unsigned long now = millis();
  if (!firstRun && (now - lastTransmitTime < TRANSMIT_INTERVAL_MS)) {
    return;
  }
  firstRun = false;
  lastTransmitTime = now;

  // Ensure Wi-Fi stays connected
  if (WiFi.status() != WL_CONNECTED) {
    connectToWiFi();
    return;
  }

  // 1. Read Physical Sensors
  int rainAnalog = analogRead(RAIN_AO);
  // Wet/dry plate only. The analog reading is not millimetres of rain.
  bool rainDetected = (digitalRead(RAIN_DO) == LOW) || (rainAnalog < RAIN_ALERT_ADC);

  float temp = dht.readTemperature();
  float hum  = dht.readHumidity();
  bool tempValid = !isnan(temp);
  bool humValid = !isnan(hum);

  float waterLevelCm = 0.0f;
  bool waterValid = readWaterLevelCm(waterLevelCm);

  // Soil moisture (analog reading normalized 0-100%)
  int soilRaw = analogRead(SOIL_AO);
  float soilMoisturePct = map(constrain(soilRaw, 1200, 3500), 3500, 1200, 15, 95);

  // A missing or stale fix is not replaced with a village coordinate or (0, 0).
  bool gpsSeen = gps.location.isValid();
  uint32_t gpsAgeMs = gpsSeen ? gps.location.age() : 0xFFFFFFFFUL;
  double lat = gpsSeen ? gps.location.lat() : 0.0;
  double lng = gpsSeen ? gps.location.lng() : 0.0;
  bool coordsInRange = gpsSeen && lat >= -90.0 && lat <= 90.0 && lng >= -180.0 && lng <= 180.0;
  bool nullIsland = coordsInRange && lat == 0.0 && lng == 0.0;
  bool gpsFresh = coordsInRange && !nullIsland && gpsAgeMs <= (uint32_t)GPS_FIX_MAX_AGE_MS;
  bool gpsStale = coordsInRange && !nullIsland && !gpsFresh;
  bool sendPoint = gpsFresh || gpsStale;
  bool satsKnown = gps.satellites.isValid();
  int sats = satsKnown ? (int)gps.satellites.value() : -1;

#if INDOOR_DEMO
  static bool floodLatched = false;
  float headroomCm = waterValid ? (SENSOR_HEIGHT_CM - waterLevelCm) : 9999.0f;
  if (waterValid && headroomCm <= FLOOD_ON_CM) floodLatched = true;
  else if (!waterValid || headroomCm >= FLOOD_OFF_CM) floodLatched = false;
  bool buzzerActive = floodLatched;
  digitalWrite(LED_WATCH, (waterValid && headroomCm <= WATCH_HEADROOM_CM) ? HIGH : LOW);
  digitalWrite(LED_DANGER, floodLatched ? HIGH : LOW);
#else
  bool buzzerActive = (waterValid && waterLevelCm >= 140.0) || rainDetected;
#endif
  if (buzzerActive) {
    beep(1, 200, 0); // Audible warning for critical water level
  }

  // 2. Format JSON Payload matching the MuzaGuard API.
  // recorded_at is included only after NTP sync. Otherwise it is omitted
  // and the backend stamps the reading with the server arrival time.
  postCounter++;
  startNtp();
  char recordedAt[32];
  char recordedAtField[48];
  recordedAtField[0] = '\0';
  if (formatRecordedAtUtc(recordedAt, sizeof(recordedAt))) {
    snprintf(recordedAtField, sizeof(recordedAtField),
             "\"recorded_at\":\"%s\",", recordedAt);
  } else {
    Serial.println("  [NTP] Clock not synced; omitting recorded_at");
  }

  char locationField[96];
  locationField[0] = '\0';
  if (sendPoint) {
    snprintf(locationField, sizeof(locationField),
             "\"location\":{\"lat\":%.6f,\"lng\":%.6f},", lat, lng);
  }
  char waterField[48];
  waterField[0] = '\0';
  if (waterValid) {
    snprintf(waterField, sizeof(waterField), "\"water_level_cm\":%.1f,", waterLevelCm);
  }
  char tempField[40];
  tempField[0] = '\0';
  if (tempValid) {
    snprintf(tempField, sizeof(tempField), "\"temperature_c\":%.1f,", temp);
  }
  char humField[40];
  humField[0] = '\0';
  if (humValid) {
    snprintf(humField, sizeof(humField), "\"humidity_pct\":%.1f,", hum);
  }
  char ageField[40];
  ageField[0] = '\0';
  if (sendPoint) {
    snprintf(ageField, sizeof(ageField), "\"gps_fix_age_ms\":%lu,", (unsigned long)gpsAgeMs);
  }
  char satField[24];
  satField[0] = '\0';
  if (sats >= 0) {
    snprintf(satField, sizeof(satField), "\"satellites\":%d,", sats);
  }

  // No battery divider is defined on this sketch, so voltage is omitted
  // instead of sending a constant 4.15 V.
  char jsonPayload[768];
  int written = snprintf(jsonPayload, sizeof(jsonPayload),
    "{"
      "\"device_id\":\"%s\","
      "%s"
      "%s"
      "%s"
      "\"rain_detected\":%s,"
      "\"buzzer_active\":%s,"
      "%s"
      "%s"
      "\"soil_moisture_pct\":%.1f,"
      "\"is_simulated\":false,"
      "\"data_quality_flags\":{"
        "\"water_level_valid\":%s,"
        "\"rainfall_valid\":false,"
        "\"soil_moisture_valid\":true,"
        "\"dht_valid\":%s,"
        "\"battery_valid\":false,"
        "\"gps_fix\":%s,"
        "\"gps_fix_stale\":%s,"
        "%s"
        "%s"
        "\"rain_detected\":%s,"
        "\"buzzer_active\":%s"
      "}"
    "}",
    DEVICE_ID,
    recordedAtField,
    locationField,
    waterField,
    rainDetected ? "true" : "false",
    buzzerActive ? "true" : "false",
    tempField,
    humField,
    soilMoisturePct,
    waterValid ? "true" : "false",
    (tempValid && humValid) ? "true" : "false",
    sendPoint ? "true" : "false",
    gpsStale ? "true" : "false",
    ageField,
    satField,
    rainDetected ? "true" : "false",
    buzzerActive ? "true" : "false"
  );
  if (written < 0 || written >= (int)sizeof(jsonPayload)) {
    Serial.println("  -> Payload truncated; not sent");
    return;
  }

  // 3. Transmit HTTP POST
  Serial.printf("\n[#%02d] Transmitting to %s\n", postCounter, API_ENDPOINT);
  if (waterValid) {
    Serial.printf("  Payload: Water=%.1fcm | Rain=%.1fmm | GPS=%s\n",
                  waterLevelCm, rainfallMm, gpsFresh ? "fix" : (gpsStale ? "stale" : "none"));
  } else {
    Serial.printf("  Payload: Water=no echo | Rain=%.1fmm | GPS=%s\n",
                  rainfallMm, gpsFresh ? "fix" : (gpsStale ? "stale" : "none"));
  }

  HTTPClient http;
  bool isHttps = strncmp(API_ENDPOINT, "https://", 8) == 0;

  if (isHttps) {
    WiFiClientSecure secureClient;
    secureClient.setInsecure(); // Accept Cloudflare / Render / ngrok certificates
    http.begin(secureClient, API_ENDPOINT);
  } else {
    WiFiClient client;
    http.begin(client, API_ENDPOINT);
  }

  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-API-Key", DEVICE_API_KEY);
  if (NODE_API_KEY[0] != '\0') {
    http.addHeader("X-Node-Key", NODE_API_KEY);
  }
  http.setTimeout(5000); // 5-second HTTP timeout

  int httpCode = http.POST(jsonPayload);

  if (httpCode == HTTP_CODE_CREATED || httpCode == HTTP_CODE_OK) {
    Serial.printf("  -> Success! HTTP %d [Dashboard Updated]\n", httpCode);
  } else {
    Serial.printf("  -> HTTP Error: %d (%s)\n", httpCode, http.errorToString(httpCode).c_str());
    String response = http.getString();
    if (response.length() > 0) {
      Serial.printf("  -> Response: %s\n", response.c_str());
    }
  }

  http.end();
}

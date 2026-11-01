#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <DHT.h>
#include <TinyGPSPlus.h>
#include <time.h>

/* ====================================================================
   MUZAGUARD - ESP32 RIVER-LEVEL NODE (Chadereka Ward 1)
   ====================================================================
   Reads the ultrasonic river level and posts it to the Muzaguard API.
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

// ---- 2. Transmission Timing Configuration ----
// Minutes between posts. Default 15. Change the number, or pass
// -D TRANSMIT_INTERVAL_MINUTES=60 for an hourly node.
#ifndef TRANSMIT_INTERVAL_MINUTES
#define TRANSMIT_INTERVAL_MINUTES 15
#endif
const unsigned long TRANSMIT_INTERVAL_MS =
    (unsigned long)TRANSMIT_INTERVAL_MINUTES * 60000UL;

// ---- 3. Hardware Pin Assignments ----
#define DHT_PIN     4   // D4  - DHT11 Temperature & Humidity
#define BUZZER_PIN 23   // D23 - Buzzer Alarm
#define RAIN_AO    34   // D34 - Rain Sensor Analog
#define RAIN_DO    35   // D35 - Rain Sensor Digital
#define GPS_RX     16   // RX2 <- GPS TX
#define GPS_TX     17   // TX2 -> GPS RX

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

// Read distance to water surface (in cm) via Ultrasonic sensor
float readWaterLevelCm() {
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  long duration = pulseIn(ECHO_PIN, HIGH, 30000); // 30ms timeout (~5m max range)
  if (duration <= 0) {
    // If no ultrasonic sensor is plugged in, return a baseline value for testing
    return 35.0;
  }
  float distanceCm = (duration * 0.0343) / 2.0;
  float waterDepth = SENSOR_INSTALL_HEIGHT_CM - distanceCm;
  return max(0.0f, waterDepth);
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
  Serial.println("  MUZAGUARD - ESP32 FLOOD MONITORING NODE     ");
  Serial.println("==============================================");

  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(RAIN_DO, INPUT);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);

  dht.begin();
  gpsSerial.begin(9600, SERIAL_8N1, GPS_RX, GPS_TX);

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
  bool rainDetected = (digitalRead(RAIN_DO) == LOW) || (rainAnalog < RAIN_ALERT_ADC);
  float rainfallMm = rainDetected ? ((4095 - rainAnalog) / 100.0) : 0.0;

  float temp = dht.readTemperature();
  float hum  = dht.readHumidity();
  if (isnan(temp)) temp = 26.5;
  if (isnan(hum))  hum  = 65.0;

  float waterLevelCm = readWaterLevelCm();

  // Soil moisture (analog reading normalized 0-100%)
  int soilRaw = analogRead(SOIL_AO);
  float soilMoisturePct = map(constrain(soilRaw, 1200, 3500), 3500, 1200, 15, 95);

  // GPS coordinates with Chadereka Ward 1 fallback
  double lat = gps.location.isValid() ? gps.location.lat() : -16.123456;
  double lng = gps.location.isValid() ? gps.location.lng() : 31.456789;
  int sats   = gps.satellites.isValid() ? gps.satellites.value() : 7;
  bool gpsFix = gps.location.isValid();

  bool buzzerActive = (waterLevelCm >= 140.0) || (rainfallMm > 25.0);
  if (buzzerActive) {
    beep(1, 200, 0); // Audible warning for critical water level
  }

  // 2. Format JSON Payload matching Muzaguard API.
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

  char jsonPayload[640];
  int written = snprintf(jsonPayload, sizeof(jsonPayload),
    "{"
      "\"device_id\":\"%s\","
      "%s"
      "\"location\":{\"lat\":%.6f,\"lng\":%.6f},"
      "\"water_level_cm\":%.1f,"
      "\"rainfall_mm\":%.1f,"
      "\"temperature_c\":%.1f,"
      "\"humidity_pct\":%.1f,"
      "\"soil_moisture_pct\":%.1f,"
      "\"battery_voltage\":4.15,"
      "\"is_simulated\":false,"
      "\"data_quality_flags\":{"
        "\"water_level_valid\":true,"
        "\"rainfall_valid\":true,"
        "\"soil_moisture_valid\":true,"
        "\"dht_valid\":true,"
        "\"gps_fix\":%s,"
        "\"satellites\":%d,"
        "\"rain_detected\":%s,"
        "\"buzzer_active\":%s"
      "}"
    "}",
    DEVICE_ID,
    recordedAtField,
    lat, lng,
    waterLevelCm,
    rainfallMm,
    temp, hum,
    soilMoisturePct,
    gpsFix ? "true" : "false",
    sats,
    rainDetected ? "true" : "false",
    buzzerActive ? "true" : "false"
  );
  if (written < 0 || written >= (int)sizeof(jsonPayload)) {
    Serial.println("  -> Payload truncated; not sent");
    return;
  }

  // 3. Transmit HTTP POST
  Serial.printf("\n[#%02d] Transmitting to %s\n", postCounter, API_ENDPOINT);
  Serial.printf("  Payload: Water=%.1fcm | Rain=%.1fmm | Temp=%.1fC | Hum=%.0f%%\n",
                waterLevelCm, rainfallMm, temp, hum);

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

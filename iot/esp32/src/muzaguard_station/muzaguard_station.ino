/*
  ESP32 weather + flood alarm station
  Board: ESP32 Dev Module, Serial Monitor at 115200

  Libraries (Library Manager):
    - DHT sensor library (Adafruit)
    - Adafruit Unified Sensor (Adafruit)
    - TinyGPSPlus (Mikal Hart)

  Build one part at a time: set only the part you are testing to true.

  WiFi + MuzaGuard upload: fill in the 5 values in the "WiFi + MuzaGuard" block.
  ESP32 only joins 2.4 GHz WiFi (a phone hotspot works).
*/

#include <DHT.h>
#include <TinyGPSPlus.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <string.h>

// ---------- WiFi + MuzaGuard ----------
// Fill the Wi-Fi name and password on the device before flashing.
// Do not commit them.
const char *WIFI_SSID = "";
const char *WIFI_PASS = "";
const char *API_URL = "https://muzaguard-backend.onrender.com/api/sensors/readings/";
const char *DEVICE_KEY = "change-me";       // must match MUZAGUARD_DEVICE_API_KEY on the server
const char *NODE_KEY = "";                  // station key from the dashboard, or leave "" if none
const char *DEVICE_ID = "ESP32-STATION-01"; // exactly as registered on the Monitoring Nodes page
const bool USE_WIFI = true;
const unsigned long SEND_EVERY_MS = 3UL * 1000UL; // live post every 3 seconds (keep between 2 and 5)
const unsigned long FIRST_SEND_MS = 2UL * 1000UL;
const float SENSOR_HEIGHT_CM = 30.0f; // sensor face to bed when empty
const float WATCH_GAP_CM = 10.0f;     // 20 cm water level
const float DANGER_GAP_CM = 5.0f;     // 25 cm water level

// ---------- Switch parts on and off while you build ----------
const bool USE_ULTRASONIC = true;
const bool USE_DHT = true;
const bool USE_GPS = true;
const bool USE_RAIN = true;

// ---------- Pins ----------
const int PIN_TRIG = 5;
const int PIN_ECHO = 18; // through level shifter or 1k/2.2k divider
const int PIN_DHT = 4;
const int PIN_GPS_RX = 16; // ESP32 receives here (GPS TX goes to this pin)
const int PIN_GPS_TX = 17; // ESP32 sends here (GPS RX goes to this pin)
const int PIN_RAIN_AO = 34;
const int PIN_RAIN_DO = 35;
const int PIN_BUZZER = 23;
const int PIN_G1 = 25;
const int PIN_G2 = 26;
const int PIN_AMBER = 27;
const int PIN_RED = 14; // your one working red LED. Change to 13 if it is on D13

// ---------- Settings ----------
const float FLOOD_ON_CM = DANGER_GAP_CM; // buzzer when the gap is 5 cm
const float FLOOD_OFF_CM = 7.0f;         // alarm clears only above this (stops flicker)
const int RAIN_THRESHOLD = 2500; // rain when AO drops below this. Set it between your dry and wet readings
const int RAIN_HYST = 150;       // rain clears when reading rises this far above threshold

DHT dht(PIN_DHT, DHT11);
TinyGPSPlus gps;

// ---------- State ----------
float distanceCm = -1;
bool waterAlarm = false;

int rainRaw = 0;
int rainThr = RAIN_THRESHOLD;
bool raining = false;
bool rainBeepActive = false;
unsigned long rainStartMs = 0;

float tempC = NAN;
float hum = NAN;

bool flashOn = false;
unsigned long tRain = 0, tWater = 0, tDht = 0, tPrint = 0, tFlash = 0, tSend = 0, tWifi = 0;
// 0 normal, 1 watch, 2 warning, 3 emergency. Local danger gap forces 3.
int serverLevel = 0;
bool firstSendDone = false;

// ---------- Helpers ----------
int readAvg(int pin, int samples)
{
  long sum = 0;
  for (int i = 0; i < samples; i++)
  {
    sum += analogRead(pin);
    delayMicroseconds(200);
  }
  return (int)(sum / samples);
}

float readDistanceOnce()
{
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(4);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long dur = pulseIn(PIN_ECHO, HIGH, 30000UL); // 30 ms timeout
  if (dur == 0)
    return -1;
  return dur * 0.0343f / 2.0f;
}

float readDistanceMedian()
{
  // Five quick samples. The median drops a single ultrasonic spike.
  float v[5];
  int n = 0;
  for (int i = 0; i < 5; i++)
  {
    float d = readDistanceOnce();
    if (d >= 2.0f && d <= 400.0f)
      v[n++] = d;
    delay(5);
  }
  if (n == 0)
    return -1;
  for (int i = 0; i < n - 1; i++)
  {
    for (int j = i + 1; j < n; j++)
    {
      if (v[j] < v[i])
      {
        float t = v[i];
        v[i] = v[j];
        v[j] = t;
      }
    }
  }
  return v[n / 2];
}

// ---------- Updates ----------
void updateWater()
{
  if (!USE_ULTRASONIC)
    return;
  distanceCm = readDistanceMedian();
  if (distanceCm < 0)
    return; // no echo: keep previous alarm state
  if (!waterAlarm && distanceCm <= FLOOD_ON_CM)
  {
    waterAlarm = true;
  }
  else if (waterAlarm && distanceCm >= FLOOD_OFF_CM)
  {
    waterAlarm = false;
  }
}

void updateRain()
{
  if (!USE_RAIN)
    return;
  rainRaw = readAvg(PIN_RAIN_AO, 16);
  // Wet pad gives a LOWER reading. Higher threshold = more sensitive.
  if (!raining && rainRaw < rainThr)
  {
    raining = true;
    rainBeepActive = true;
    rainStartMs = millis();
  }
  else if (raining && rainRaw > rainThr + RAIN_HYST)
  {
    raining = false;
  }
}

void updateDht()
{
  if (!USE_DHT)
    return;
  hum = dht.readHumidity();
  tempC = dht.readTemperature();
}

int effectiveLevel()
{
  // Danger gap is a local emergency even when the network is down.
  if (USE_ULTRASONIC && distanceCm >= 0 && distanceCm <= DANGER_GAP_CM)
    return 3;
  return serverLevel;
}

bool buzzerOnNow(unsigned long now)
{
  int level = effectiveLevel();
  if (level <= 0)
  {
    if (!rainBeepActive)
      return false;
    unsigned long t = now - rainStartMs;
    if (t >= 900)
    {
      rainBeepActive = false;
      return false;
    }
    return (t / 150) % 2 == 0;
  }
  if (level == 1)
  {
    // Watch: one short beep every 4 seconds.
    return (now % 4000UL) < 120UL;
  }
  if (level == 2)
  {
    // Warning: two short beeps, then a pause.
    unsigned long phase = now % 3000UL;
    return phase < 120UL || (phase >= 240UL && phase < 360UL);
  }
  // Emergency: fast alarm.
  return ((now / 150UL) % 2UL) == 0UL;
}

void updateOutputs(unsigned long now)
{
  int level = effectiveLevel();
  bool buzz = buzzerOnNow(now);
  bool alarm = level >= 3 || waterAlarm;

  digitalWrite(PIN_G1, alarm ? LOW : HIGH);
  digitalWrite(PIN_G2, alarm ? LOW : HIGH);
  digitalWrite(PIN_AMBER, raining || level == 1 || level == 2 ? HIGH : LOW);
  digitalWrite(PIN_RED, alarm && flashOn ? HIGH : LOW);
  digitalWrite(PIN_BUZZER, buzz ? HIGH : LOW);
}

void printReport()
{
  Serial.println("-------------------------------");
  Serial.printf("Station running, uptime %lu s\n", millis() / 1000);

  if (USE_ULTRASONIC)
  {
    if (distanceCm < 0)
    {
      Serial.println("Water : NO ECHO (check HC-SR04 power, shifter, Trig/Echo)");
    }
    else
    {
      const char *band = distanceCm <= DANGER_GAP_CM ? "DANGER" : distanceCm <= WATCH_GAP_CM ? "WATCH" : "OK";
      Serial.printf("Water : %.1f cm gap  %s  %s\n", distanceCm, band, waterAlarm ? "BUZZER" : "quiet");
    }
  }

  if (USE_RAIN)
  {
    Serial.printf("Rain  : AO=%d  threshold=%d  DO=%d  %s\n",
                  rainRaw, rainThr, digitalRead(PIN_RAIN_DO), raining ? "RAINING" : "dry");
  }

  if (USE_DHT)
  {
    if (isnan(tempC) || isnan(hum))
    {
      Serial.println("DHT11 : read failed (check wiring and the 2.2k pull-up)");
    }
    else
    {
      Serial.printf("DHT11 : %.1f C  %.0f %%RH\n", tempC, hum);
    }
  }

  if (USE_GPS)
  {
    if (gps.charsProcessed() < 10)
    {
      Serial.println("GPS   : no data (check TX/RX wires and 3V3)");
    }
    else if (!gps.location.isValid())
    {
      int sats = gps.satellites.isValid() ? (int)gps.satellites.value() : 0;
      Serial.printf("GPS   : searching, sats=%d (go outside, first fix can take minutes)\n", sats);
    }
    else
    {
      Serial.printf("GPS   : %.6f, %.6f  sats=%d  alt=%.0f m\n",
                    gps.location.lat(), gps.location.lng(),
                    (int)gps.satellites.value(), gps.altitude.meters());
    }
  }
}

// ---------- WiFi + MuzaGuard upload ----------
bool wifiConfigured()
{
  return USE_WIFI && WIFI_SSID[0] != '\0';
}

void ensureWifi(unsigned long now, bool waitBriefly)
{
  if (!wifiConfigured())
    return;
  if (WiFi.status() == WL_CONNECTED)
    return;
  // Do not block the sensor loop on a long join. A short wait runs once at boot.
  if (!waitBriefly && tWifi != 0 && now - tWifi < 4000UL)
    return;
  tWifi = now;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  if (!waitBriefly)
  {
    Serial.println("WiFi  : rejoining");
    return;
  }
  Serial.print("WiFi  : connecting");
  for (int i = 0; i < 8 && WiFi.status() != WL_CONNECTED; i++)
  {
    delay(500);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED)
  {
    Serial.print(" connected, IP ");
    Serial.println(WiFi.localIP());
  }
  else
  {
    Serial.println(" failed, will retry without blocking");
  }
}

bool appendJson(char *buf, size_t cap, size_t *used, const char *piece)
{
  size_t len = strlen(piece);
  if (*used + len >= cap)
    return false;
  memcpy(buf + *used, piece, len);
  *used += len;
  buf[*used] = '\0';
  return true;
}

void sendToMuzaGuard(unsigned long now)
{
  if (!wifiConfigured())
    return;
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("API   : WiFi down, skip this post");
    ensureWifi(now, false);
    return;
  }

  updateWater();

  bool waterValid = USE_ULTRASONIC && distanceCm >= 0;
  bool dhtValid = USE_DHT && !isnan(tempC) && !isnan(hum);
  bool gpsFix = USE_GPS && gps.location.isValid() && gps.location.age() < 10000 &&
                !(gps.location.lat() == 0.0 && gps.location.lng() == 0.0);
  bool buzzerOn = effectiveLevel() > 0 || waterAlarm || rainBeepActive;

  char body[768];
  size_t used = 0;
  body[0] = '\0';
  char piece[160];
  snprintf(piece, sizeof(piece), "{\"device_id\":\"%s\"", DEVICE_ID);
  if (!appendJson(body, sizeof(body), &used, piece))
    return;
  if (waterValid)
  {
    float level = SENSOR_HEIGHT_CM - distanceCm;
    if (level < 0)
      level = 0;
    snprintf(piece, sizeof(piece), ",\"water_level_cm\":%.1f", level);
    if (!appendJson(body, sizeof(body), &used, piece))
      return;
  }
  if (dhtValid)
  {
    snprintf(piece, sizeof(piece), ",\"temperature_c\":%.1f,\"humidity_pct\":%.1f", tempC, hum);
    if (!appendJson(body, sizeof(body), &used, piece))
      return;
  }
  if (gpsFix)
  {
    snprintf(piece, sizeof(piece), ",\"location\":{\"lat\":%.6f,\"lng\":%.6f}", gps.location.lat(), gps.location.lng());
    if (!appendJson(body, sizeof(body), &used, piece))
      return;
  }
  snprintf(piece, sizeof(piece),
           ",\"data_quality_flags\":{\"water_level_valid\":%s,\"rainfall_valid\":false,\"dht_valid\":%s,\"gps_fix\":%s,\"gps_fix_stale\":false",
           waterValid ? "true" : "false", dhtValid ? "true" : "false", gpsFix ? "true" : "false");
  if (!appendJson(body, sizeof(body), &used, piece))
    return;
  if (gps.satellites.isValid())
  {
    snprintf(piece, sizeof(piece), ",\"satellites\":%d", (int)gps.satellites.value());
    if (!appendJson(body, sizeof(body), &used, piece))
      return;
  }
  snprintf(piece, sizeof(piece), ",\"rain_detected\":%s,\"buzzer_active\":%s}}",
           raining ? "true" : "false", buzzerOn ? "true" : "false");
  if (!appendJson(body, sizeof(body), &used, piece))
    return;

  HTTPClient http;
  WiFiClientSecure secure;
  WiFiClient plain;
  bool https = strncmp(API_URL, "https", 5) == 0;
  if (https)
  {
    secure.setInsecure();
    http.begin(secure, API_URL);
  }
  else
  {
    http.begin(plain, API_URL);
  }
  // A hung request must not stall the next sample for 10 seconds.
  http.setTimeout(3500);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-API-Key", DEVICE_KEY);
  if (strlen(NODE_KEY) > 0)
    http.addHeader("X-Node-Key", NODE_KEY);

  Serial.printf("API   : sending %s\n", body);
  int code = http.POST((uint8_t *)body, used);
  if (code == 201)
  {
    String reply = http.getString();
    if (reply.indexOf("\"alert_level\":\"emergency\"") >= 0 || reply.indexOf("\"alert_level\": \"emergency\"") >= 0)
      serverLevel = 3;
    else if (reply.indexOf("\"alert_level\":\"warning\"") >= 0 || reply.indexOf("\"alert_level\": \"warning\"") >= 0)
      serverLevel = 2;
    else if (reply.indexOf("\"alert_level\":\"watch\"") >= 0 || reply.indexOf("\"alert_level\": \"watch\"") >= 0)
      serverLevel = 1;
    else
      serverLevel = 0;
    Serial.printf("API   : saved (201) level %d\n", serverLevel);
  }
  else if (code == 401)
    Serial.println("API   : 401 wrong or missing DEVICE_KEY");
  else if (code == 403)
    Serial.println("API   : 403 this station needs its NODE_KEY");
  else if (code == 400)
    Serial.printf("API   : 400 bad data: %s\n", http.getString().c_str());
  else if (code < 0)
    Serial.printf("API   : timeout or drop (%s)\n", http.errorToString(code).c_str());
  else
    Serial.printf("API   : reply %d\n", code);
  http.end();
}

void selfTest()
{
  digitalWrite(PIN_G1, HIGH);
  digitalWrite(PIN_G2, HIGH);
  digitalWrite(PIN_AMBER, HIGH);
  digitalWrite(PIN_RED, HIGH);
  digitalWrite(PIN_BUZZER, HIGH);
  delay(150);
  digitalWrite(PIN_BUZZER, LOW);
  delay(450);
  digitalWrite(PIN_G1, LOW);
  digitalWrite(PIN_G2, LOW);
  digitalWrite(PIN_AMBER, LOW);
  digitalWrite(PIN_RED, LOW);
}

void setup()
{
  Serial.begin(115200);
  delay(500);

  const int outs[] = {PIN_BUZZER, PIN_G1, PIN_G2, PIN_AMBER, PIN_RED, PIN_TRIG};
  for (int i = 0; i < 6; i++)
  {
    pinMode(outs[i], OUTPUT);
    digitalWrite(outs[i], LOW);
  }
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_RAIN_DO, INPUT);

  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);

  dht.begin();
  Serial2.setRxBufferSize(1024);
  Serial2.begin(9600, SERIAL_8N1, PIN_GPS_RX, PIN_GPS_TX);

  Serial.println();
  Serial.println("Flood station starting...");
  selfTest();
  if (!wifiConfigured())
    Serial.println("WiFi  : name not set; fill WIFI_SSID on the device");
  else
    ensureWifi(millis(), true);
}

void loop()
{
  unsigned long now = millis();

  if (USE_GPS)
  {
    while (Serial2.available())
      gps.encode(Serial2.read());
  }

  if (now - tFlash >= 250)
  {
    tFlash = now;
    flashOn = !flashOn;
  }
  if (now - tRain >= 100)
  {
    tRain = now;
    updateRain();
  }
  if (now - tWater >= 500)
  {
    tWater = now;
    updateWater();
  }
  if (now - tDht >= 2000)
  {
    tDht = now;
    updateDht();
  }
  if (now - tPrint >= 2000)
  {
    tPrint = now;
    printReport();
  }
  if (wifiConfigured() && WiFi.status() != WL_CONNECTED)
    ensureWifi(now, false);
  if ((!firstSendDone && now >= FIRST_SEND_MS) || (firstSendDone && now - tSend >= SEND_EVERY_MS))
  {
    tSend = now;
    firstSendDone = true;
    sendToMuzaGuard(now);
  }

  updateOutputs(now);
}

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

// ---------- WiFi + MuzaGuard ----------
// const char* WIFI_SSID   = "boardroom";
// const char* WIFI_PASS   = "Boardroom@2025#";
const char *WIFI_SSID = "hokoyonehondo";
const char *WIFI_PASS = "68d56b4226d0";
const char *API_URL = "https://muzaguard-backend.onrender.com/api/sensors/readings/";
const char *DEVICE_KEY = "change-me";       // must match MUZAGUARD_DEVICE_API_KEY on the server
const char *NODE_KEY = "";                  // station key from the dashboard, or leave "" if none
const char *DEVICE_ID = "ESP32-STATION-01"; // exactly as registered on the Monitoring Nodes page
const bool USE_WIFI = true;
const unsigned long SEND_EVERY_MS = 5UL * 1000UL; // send every 5 seconds //5UL * 60UL * 1000UL;  // every 5 minutes (use 15 later)
const float SENSOR_HEIGHT_CM = 30.0;              // distance from HC-SR04 down to the riverbed / bottom when empty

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
const float FLOOD_ON_CM = 5.0;   // alarm when water surface is this close
const float FLOOD_OFF_CM = 7.0;  // alarm clears only above this (stops flicker)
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
unsigned long tRain = 0, tWater = 0, tDht = 0, tPrint = 0, tFlash = 0, tSend = 0;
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
  float v[3];
  int n = 0;
  for (int i = 0; i < 3; i++)
  {
    float d = readDistanceOnce();
    if (d >= 2.0 && d <= 400.0)
      v[n++] = d;
    delay(20);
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

void updateOutputs(unsigned long now)
{
  bool buzz = false;

  digitalWrite(PIN_G1, waterAlarm ? LOW : HIGH);
  digitalWrite(PIN_G2, waterAlarm ? LOW : HIGH);
  digitalWrite(PIN_AMBER, raining ? HIGH : LOW);

  if (waterAlarm)
  {
    digitalWrite(PIN_RED, flashOn ? HIGH : LOW);
    if (flashOn)
      buzz = true;
  }
  else
  {
    digitalWrite(PIN_RED, LOW);
  }

  if (rainBeepActive)
  {
    unsigned long t = now - rainStartMs;
    if (t >= 900)
    {
      rainBeepActive = false;
    }
    else if ((t / 150) % 2 == 0)
    {
      buzz = true; // three short beeps
    }
  }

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
      Serial.printf("Water : %.1f cm  %s\n", distanceCm, waterAlarm ? "** FLOOD ALARM **" : "OK");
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
void connectWifi()
{
  if (!USE_WIFI)
    return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("WiFi  : connecting");
  for (int i = 0; i < 20 && WiFi.status() != WL_CONNECTED; i++)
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
    Serial.println(" failed, will retry later");
  }
}

void sendToMuzaGuard()
{
  if (!USE_WIFI)
    return;
  if (WiFi.status() != WL_CONNECTED)
  {
    Serial.println("API   : WiFi not connected, retrying");
    WiFi.reconnect();
    return;
  }

  bool waterValid = USE_ULTRASONIC && distanceCm >= 0;
  bool dhtValid = USE_DHT && !isnan(tempC) && !isnan(hum);
  bool gpsFix = USE_GPS && gps.location.isValid() && gps.location.age() < 10000 &&
                !(gps.location.lat() == 0.0 && gps.location.lng() == 0.0);
  bool buzzerOn = waterAlarm || rainBeepActive;

  String j = "{";
  j += "\"device_id\":\"" + String(DEVICE_ID) + "\"";
  if (waterValid)
  {
    float level = SENSOR_HEIGHT_CM - distanceCm;
    if (level < 0)
      level = 0;
    j += ",\"water_level_cm\":" + String(level, 1);
  }
  if (dhtValid)
  {
    j += ",\"temperature_c\":" + String(tempC, 1);
    j += ",\"humidity_pct\":" + String(hum, 1);
  }
  if (gpsFix)
  {
    j += ",\"location\":{\"lat\":" + String(gps.location.lat(), 6) +
         ",\"lng\":" + String(gps.location.lng(), 6) + "}";
  }
  j += ",\"data_quality_flags\":{";
  j += "\"water_level_valid\":" + String(waterValid ? "true" : "false");
  j += ",\"rainfall_valid\":false"; // this rain sensor detects wet/dry, it cannot measure mm
  j += ",\"dht_valid\":" + String(dhtValid ? "true" : "false");
  j += ",\"gps_fix\":" + String(gpsFix ? "true" : "false");
  j += ",\"gps_fix_stale\":false";
  if (gps.satellites.isValid())
    j += ",\"satellites\":" + String((int)gps.satellites.value());
  j += ",\"rain_detected\":" + String(raining ? "true" : "false");
  j += ",\"buzzer_active\":" + String(buzzerOn ? "true" : "false");
  j += "}}";

  HTTPClient http;
  WiFiClientSecure secure;
  WiFiClient plain;
  bool https = String(API_URL).startsWith("https");
  if (https)
  {
    secure.setInsecure(); // skips certificate check (same as the MuzaGuard firmware)
    http.begin(secure, API_URL);
  }
  else
  {
    http.begin(plain, API_URL);
  }
  http.setTimeout(10000);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-API-Key", DEVICE_KEY);
  if (strlen(NODE_KEY) > 0)
    http.addHeader("X-Node-Key", NODE_KEY);

  Serial.println("API   : sending " + j);
  int code = http.POST(j);
  if (code == 201)
    Serial.println("API   : saved (201)");
  else if (code == 401)
    Serial.println("API   : 401 wrong or missing DEVICE_KEY");
  else if (code == 403)
    Serial.println("API   : 403 this station needs its NODE_KEY");
  else if (code == 400)
    Serial.println("API   : 400 bad data: " + http.getString());
  else if (code < 0)
    Serial.printf("API   : could not reach server (%s)\n", http.errorToString(code).c_str());
  else
    Serial.printf("API   : reply %d %s\n", code, http.getString().c_str());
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
  connectWifi();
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
  if ((!firstSendDone && now > 15000) || (firstSendDone && now - tSend >= SEND_EVERY_MS))
  {
    tSend = now;
    firstSendDone = true;
    sendToMuzaGuard();
  }

  updateOutputs(now);
}

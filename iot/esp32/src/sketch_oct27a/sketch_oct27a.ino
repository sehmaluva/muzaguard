#include <DHT.h>
#include <TinyGPSPlus.h>

#define DHT_PIN    4    // D4
#define BUZZER_PIN 23   // D23
#define RAIN_AO    34   // D34
#define RAIN_DO    35   // D35
#define GPS_RX     16   // RX2  <- GPS TX
#define GPS_TX     17   // TX2  -> GPS RX

const int RAIN_ALERT_ADC = 2500;  // wetter = lower; tune with Serial Monitor

DHT dht(DHT_PIN, DHT11);
TinyGPSPlus gps;
HardwareSerial gpsSerial(2);

void beep(int times, int onMs, int offMs) {
  for (int i = 0; i < times; i++) {
    digitalWrite(BUZZER_PIN, HIGH);
    delay(onMs);
    digitalWrite(BUZZER_PIN, LOW);
    delay(offMs);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(RAIN_DO, INPUT);
  dht.begin();
  gpsSerial.begin(9600, SERIAL_8N1, GPS_RX, GPS_TX);
  Serial.println("Station starting...");
  beep(1, 100, 0);
}

unsigned long lastRead = 0;

void loop() {
  while (gpsSerial.available()) gps.encode(gpsSerial.read());

  if (millis() - lastRead < 2000) return;
  lastRead = millis();

  int rainAnalog = analogRead(RAIN_AO);
  bool rainDigital = digitalRead(RAIN_DO) == LOW;  // most modules go LOW when wet
  float temp = dht.readTemperature();
  float hum  = dht.readHumidity();

  Serial.printf("Rain AO: %d DO: %s | Temp: %.1f C | Hum: %.0f %%\n",
                rainAnalog, rainDigital ? "WET" : "dry", temp, hum);
  if (gps.location.isValid()) {
    Serial.printf("GPS: %.6f, %.6f (%d sats)\n",
                  gps.location.lat(), gps.location.lng(), gps.satellites.value());
  } else {
    Serial.println("GPS: waiting for fix...");
  }

  if (rainAnalog < RAIN_ALERT_ADC || rainDigital) {
    Serial.println("Rain detected");
    beep(2, 300, 300);
  }
}
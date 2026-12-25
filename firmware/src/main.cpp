#include <Arduino.h>
#include <DHT.h>
#include <math.h>

const unsigned long READ_INTERVAL_MS = 2000;
static_assert(READ_INTERVAL_MS >= 2000 && READ_INTERVAL_MS < 15000,
              "Keep DHT22 sampling slow enough and the reader online");
DHT dht(5, DHT22);
unsigned long lastRead = 0, lastHb = 0;

void hb() { Serial.println("{\"dev\":\"esp-dht\",\"hb\":1,\"fw\":\"dht-A\"}"); }

void setup() {
  Serial.begin(115200);
  dht.begin();
  hb();                                   // gửi ngay để flasher xác nhận sớm
}

void loop() {
  const unsigned long now = millis();
  if (now - lastHb >= 5000) { lastHb = now; hb(); }
  if (now - lastRead < READ_INTERVAL_MS) return;
  lastRead = now;

  const float hum = dht.readHumidity();
  const float temp = dht.readTemperature();
  if (!isfinite(temp) || !isfinite(hum)) {
    Serial.println("{\"dev\":\"esp-dht\",\"err\":\"read_fail\"}");
    return;
  }
  Serial.printf("{\"dev\":\"esp-dht\",\"temp\":%.2f,\"hum\":%.2f}\n", temp, hum);
}

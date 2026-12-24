#include <Arduino.h>
#include <DHT.h>
#include <math.h>

// Điền GPIO nối DATA của DHT11 rồi bỏ // ở dòng dưới.
// #define DHT_PIN
#ifndef DHT_PIN
#error "Dien GPIO DATA cua DHT11 vao DHT_PIN truoc khi build"
#endif

#ifndef FW_VERSION          // CI truyền vào khi build từ tag fw-<project>-v<version>
#define FW_VERSION "dev"
#endif

DHT dht(DHT_PIN, DHT11);
unsigned long seq = 0;

void setup() {
  Serial.begin(115200);
  dht.begin();
}

void loop() {
  delay(2000);
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  if (!isfinite(t) || !isfinite(h)) {
    Serial.printf("{\"dev\":\"quoc-dht\",\"seq\":%lu,\"err\":\"read_fail\",\"fw\":\"%s\"}\n", seq++, FW_VERSION);
  } else {
    Serial.printf("{\"dev\":\"quoc-dht\",\"seq\":%lu,\"temp\":%.1f,\"hum\":%.1f,\"fw\":\"%s\"}\n", seq++, t, h, FW_VERSION);
  }
}

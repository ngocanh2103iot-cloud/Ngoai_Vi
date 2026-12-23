#include <Arduino.h>
#include <DHT.h>

// Cấm GPIO6-11 (nối flash SPI -> treo, watchdog reset liên tục)
// và GPIO34-39 (chỉ input, DHT cần kéo chân xuống).
#define DHT22_PIN 5
#if (DHT22_PIN >= 6 && DHT22_PIN <= 11) || DHT22_PIN >= 34
#error "GPIO6-11 noi flash, GPIO34-39 chi input: chon chan DHT khac"
#endif

const int LED_PIN = 2;      // LED có sẵn trên board ESP32 DevKit
unsigned long last = 0;
unsigned long seq = 0;      // tăng mỗi khung, kể cả khung lỗi
String buf;
DHT dht22(DHT22_PIN, DHT22);

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  dht22.begin();
}

void loop() {
  // 1) Mỗi 2 giây gửi một khung JSON đọc DHT22 (cảm biến cần >= 2 s giữa 2 lần đọc)
  if (millis() - last >= 2000) {
    last = millis();
    float t = dht22.readTemperature(false, true);  // force: bỏ cache 2 s của thư viện
    float h = dht22.readHumidity();                // dùng lại mẫu vừa đọc ở trên
    // Lỗi đọc trả NaN; in thẳng "nan" sẽ không phải JSON hợp lệ
    if (isnan(t) || isnan(h)) {
      Serial.printf("{\"dev\":\"esp-dht22\",\"seq\":%lu,\"err\":\"read_fail\"}\n", seq++);
    } else {
      Serial.printf("{\"dev\":\"esp-dht22\",\"seq\":%lu,\"temp\":%.1f,\"hum\":%.1f}\n", seq++, t, h);
    }
  }

  // 2) Nhận lệnh dạng {"cmd":"led","value":1}
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (buf.indexOf("\"led\"") >= 0) {
        int v = buf.indexOf("\"value\":1") >= 0 ? 1 : 0;
        digitalWrite(LED_PIN, v);
        Serial.printf("{\"ack\":\"led\",\"value\":%d}\n", v);
      }
      buf = "";
    } else if (c != '\r') {           // bỏ '\r' khi terminal gửi CRLF
      if (buf.length() >= 128) buf = "";  // chặn tràn RAM khi không có '\n'
      buf += c;
    }
  }
}
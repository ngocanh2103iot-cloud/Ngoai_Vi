#include <Arduino.h>

const int LED_PIN = 2;      // LED có sẵn trên board ESP32 DevKit
const int SENSOR_PIN = 34;  // chân ADC: cắm biến trở/quang trở, hoặc để trống
unsigned long last = 0;
String buf;

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
}

void loop() {
  // 1) Mỗi 2 giây gửi một dòng JSON
  if (millis() - last >= 2000) {
    last = millis();
    int raw = analogRead(SENSOR_PIN);
    Serial.printf("{\"raw\":%d,\"uptime\":%lu}\n", raw, millis() / 1000);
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
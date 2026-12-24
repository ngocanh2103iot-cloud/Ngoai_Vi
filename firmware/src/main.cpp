#include <Arduino.h>
const int LED = 2;
unsigned long lastBlink = 0, lastHb = 0;
bool on = false;

void hb() { Serial.println("{\"dev\":\"esp-blink\",\"hb\":1,\"fw\":\"blink-A\"}"); }

void setup() {
  Serial.begin(115200);
  pinMode(LED, OUTPUT);
  hb();                                   // gửi ngay để flasher xác nhận sớm
}

void loop() {
  if (millis() - lastBlink >= 500) { lastBlink = millis(); on = !on; digitalWrite(LED, on); }
  if (millis() - lastHb >= 5000)   { lastHb = millis(); hb(); }
}
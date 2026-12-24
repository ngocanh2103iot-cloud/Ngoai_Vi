#include <Arduino.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <ArduinoJson.h>

LiquidCrystal_I2C lcd(0x27, 16, 2);   // địa chỉ thường là 0x27 hoặc 0x3F, quét I2C nếu không hiện
String buf;
unsigned long lastHb = 0;

void ack(const char* cmd, const char* err = nullptr) {
  if (err) Serial.printf("{\"dev\":\"esp-lcd\",\"ack\":\"%s\",\"err\":\"%s\"}\n", cmd, err);
  else     Serial.printf("{\"dev\":\"esp-lcd\",\"ack\":\"%s\"}\n", cmd);
}

void handle(const String& line) {
  JsonDocument doc;
  if (deserializeJson(doc, line)) { Serial.println("{\"dev\":\"esp-lcd\",\"err\":\"bad_json\"}"); return; }
  const char* cmd = doc["cmd"] | "";

  if (!strcmp(cmd, "text")) {
    int row = doc["line"] | -1;
    if (row < 0 || row > 1) return ack(cmd, "line");
    char out[17];
    snprintf(out, sizeof(out), "%-16.16s", doc["value"] | "");   // điền dấu cách cho đủ 16
    lcd.setCursor(0, row); lcd.print(out); ack(cmd);
  } else if (!strcmp(cmd, "print")) {
    int row = doc["row"] | -1, col = doc["col"] | -1;
    if (row < 0 || row > 1 || col < 0 || col > 15) return ack(cmd, "pos");
    lcd.setCursor(col, row); lcd.print((const char*)(doc["value"] | "")); ack(cmd);
  } else if (!strcmp(cmd, "clear")) {
    lcd.clear(); ack(cmd);
  } else if (!strcmp(cmd, "backlight")) {
    (doc["value"] | 1) ? lcd.backlight() : lcd.noBacklight(); ack(cmd);
  } else {
    ack(cmd, "unknown_cmd");
  }
}

void setup() {
  Serial.begin(115200);
  Serial.println("{\"dev\":\"esp-lcd\",\"stage\":\"serial_ready\"}");
  lcd.init();
  Serial.println("{\"dev\":\"esp-lcd\",\"stage\":\"lcd_init_done\"}");
  lcd.backlight();
  lcd.setCursor(0, 0); lcd.print("esp-lcd ready");
  Serial.println("{\"dev\":\"esp-lcd\",\"stage\":\"setup_done\"}");
}

void loop() {
  if (millis() - lastHb >= 5000) {                 // heartbeat để Pi biết ESP này là ai
    lastHb = millis();
    Serial.println("{\"dev\":\"esp-lcd\",\"hb\":1}");
  }
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { buf.trim(); if (buf.length()) handle(buf); buf = ""; }
    else if (buf.length() < 256) buf += c;          // chặn dòng quá dài
  }
}
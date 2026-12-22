"""reader: đọc JSON từ ESP32 qua serial, gửi lên MQTT, nhận lệnh từ MQTT ghi xuống ESP.

Biến môi trường:
  SERIAL_PORT  cổng serial (mặc định /dev/ttyUSB0; tham số dòng lệnh được ưu tiên)
  BAUD         mặc định 115200
  MQTT_HOST    địa chỉ broker; để trống = chỉ in ra màn hình
  MQTT_PORT    mặc định 1883
  TOPIC_DATA   mặc định sensor/data
  TOPIC_CMD    mặc định cmd/esp
"""
import json
import os
import sys
import time
from datetime import datetime

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else os.getenv("SERIAL_PORT", "/dev/ttyUSB0")
BAUD = int(os.getenv("BAUD", "115200"))
MQTT_HOST = os.getenv("MQTT_HOST", "")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC_DATA = os.getenv("TOPIC_DATA", "sensor/data")
TOPIC_CMD = os.getenv("TOPIC_CMD", "cmd/esp")

ser = None    # cổng serial đang mở, dùng chung với luồng MQTT
mqttc = None


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def setup_mqtt():
    global mqttc
    if not MQTT_HOST:
        log("MQTT_HOST trống → chỉ in ra màn hình")
        return
    import paho.mqtt.client as mqtt

    mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="reader")

    def on_connect(client, userdata, flags, reason_code, properties):
        log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code})")
        client.subscribe(TOPIC_CMD)

    def on_message(client, userdata, msg):
        cmd = msg.payload.decode("utf-8", errors="replace").strip()
        if ser is None or not ser.is_open:
            log(f"Bỏ lệnh vì chưa mở cổng: {cmd}")
            return
        ser.write((cmd + "\n").encode())
        log(f"→ ESP: {cmd}")

    mqttc.on_connect = on_connect
    mqttc.on_message = on_message
    mqttc.connect_async(MQTT_HOST, MQTT_PORT)
    mqttc.loop_start()   # chạy nền, tự kết nối lại nếu broker chưa sẵn sàng


def handle_line(line):
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        log(f"[text] {line}")   # log boot của ESP32, không phải JSON
        return
    if isinstance(data, dict) and "raw" in data:
        log(f"raw={data['raw']:4}  uptime={data.get('uptime')}s")
    else:
        log(f"{data}")          # ví dụ dòng ack {"ack":"led","value":1}
    if mqttc is not None:
        mqttc.publish(TOPIC_DATA, json.dumps(data))


def main():
    global ser
    setup_mqtt()
    while True:
        try:
            with serial.Serial(PORT, BAUD, timeout=1) as s:
                ser = s
                log(f"Mở {PORT} @{BAUD} (Ctrl+C để thoát)")
                while True:
                    line = s.readline().decode("utf-8", errors="replace").strip()
                    if line:
                        handle_line(line)
        except serial.SerialException as e:
            ser = None
            log(f"Lỗi serial: {e} → thử lại sau 3s")
            time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
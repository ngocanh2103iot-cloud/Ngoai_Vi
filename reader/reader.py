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
    """Trả về False nếu dòng là rác (có ký tự không giải mã được)."""
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        log(f"[text] {line}")          # log boot của ESP32 là chữ thường, vẫn hợp lệ
        return "\ufffd" not in line    # \ufffd = ký tự lỗi khi giải mã sai tốc độ
    if isinstance(data, dict) and "raw" in data:
        log(f"raw={data['raw']:4}  uptime={data.get('uptime')}s")
    else:
        log(f"{data}")
    if mqttc is not None:
        mqttc.publish(TOPIC_DATA, json.dumps(data))
    return True


def main():
    log(f"reader phiên bản {os.getenv('APP_VERSION', 'dev')}")
    global ser
    setup_mqtt()
    while True:
        try:
            with serial.Serial(PORT, BAUD, timeout=1) as s:
                time.sleep(2)              # chờ chip USB và ESP ổn định sau khi cắm
                s.baudrate = 9600          # đổi qua lại để ép driver gửi lại
                s.baudrate = BAUD          # cấu hình tốc độ xuống chip USB
                s.reset_input_buffer()     # bỏ dữ liệu cũ trong bộ đệm
                ser = s
                log(f"Mở {PORT} @{BAUD}")
                bad = 0
                while True:
                    line = s.readline().decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if handle_line(line):
                        bad = 0
                    else:
                        bad += 1
                        if bad >= 3:
                            log("3 dòng rác liên tiếp → đóng và mở lại cổng")
                            break          # thoát with → cổng tự đóng → vòng ngoài mở lại
            ser = None
            time.sleep(1)
        except serial.SerialException as e:
            ser = None
            log(f"Lỗi serial: {e} → thử lại sau 3s")
            time.sleep(3)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
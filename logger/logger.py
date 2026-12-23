"""logger: nghe MQTT topic sensor/data, ghi ra file CSV."""
import csv
import json
import os
from datetime import datetime

import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC = os.getenv("TOPIC_DATA", "sensor/data")
CSV_PATH = os.getenv("CSV_PATH", "/data/sensor.csv")


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code}), nghe {TOPIC}")
    client.subscribe(TOPIC)


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload)
    except json.JSONDecodeError:
        log(f"Bỏ qua tin không phải JSON: {msg.payload!r}")
        return
    if not isinstance(data, dict) or "ack" in data:
        return  # bỏ qua dòng xác nhận lệnh
    new_file = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["time", "dev", "data"])
        dev = data.pop("dev", "unknown")
        w.writerow([datetime.now().isoformat(timespec="seconds"), dev,
                    json.dumps(data, separators=(",", ":"))])
    log(f"Ghi [{dev}]: {data}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="logger")
client.on_connect = on_connect
client.on_message = on_message
client.connect_async(MQTT_HOST, MQTT_PORT)
client.loop_forever(retry_first_connection=True)
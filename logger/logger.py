"""logger: nghe MQTT topic sensor/<dev>, ghi ra file CSV."""
import csv
import json
import os
from datetime import datetime

import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC = os.getenv("TOPIC_DATA", "sensor/+")
CSV_PATH = os.getenv("CSV_PATH", "/data/sensor.csv")


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code}), nghe {TOPIC}")
    client.subscribe(TOPIC)


def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload)
    except ValueError:  # gồm cả payload không phải UTF-8
        log(f"Bỏ qua tin không phải JSON: {msg.payload!r}")
        return
    if not isinstance(data, dict) or "hb" in data:
        return  # heartbeat không phải số liệu; reader đã lọc, đây là phòng hờ
    new_file = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["time", "dev", "data"])
        dev = msg.topic.rsplit("/", 1)[-1]  # tên do gateway gán, đúng cả với unknown-*/-dup-*
        data.pop("dev", None)
        w.writerow([datetime.now().isoformat(timespec="seconds"), dev,
                    json.dumps(data, separators=(",", ":"))])
    log(f"Ghi [{dev}]: {data}")


if __name__ == "__main__":
    log(f"logger phiên bản {os.getenv('APP_VERSION', 'dev')}")
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="logger")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(MQTT_HOST, MQTT_PORT)
    client.loop_forever(retry_first_connection=True)

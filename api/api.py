"""api: nhận lệnh JSON qua HTTP hoặc từ Cloud (cloud/cmd), kiểm tra hợp lệ, gửi xuống ESP."""
import json
import os
from datetime import datetime
from typing import Literal

import paho.mqtt.client as mqtt
from fastapi import FastAPI
from pydantic import BaseModel, Field, ValidationError

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC_CMD = os.getenv("TOPIC_CMD", "cmd/esp")
TOPIC_CLOUD = os.getenv("TOPIC_CLOUD", "cloud/cmd")


class Command(BaseModel):
    cmd: Literal["led"]               # chỉ chấp nhận lệnh có trong danh sách
    value: int = Field(ge=0, le=1)    # LED chỉ nhận 0 hoặc 1


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def forward(c: Command, source: str):
    """Gửi lệnh đã hợp lệ xuống ESP. source = 'http' hoặc 'cloud'."""
    payload = json.dumps(c.model_dump(), separators=(",", ":"))
    info = mqttc.publish(TOPIC_CMD, payload)
    log(f"[{source}] → {TOPIC_CMD}: {payload}")
    return payload, info.rc == mqtt.MQTT_ERR_SUCCESS


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code}), nghe {TOPIC_CLOUD}")
    client.subscribe(TOPIC_CLOUD)


def on_message(client, userdata, msg):
    try:
        c = Command.model_validate_json(msg.payload)   # cùng bộ kiểm tra với HTTP
    except ValidationError as e:
        log(f"[cloud] TỪ CHỐI {msg.payload!r}: {e.error_count()} lỗi")
        return
    forward(c, "cloud")


mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="api")
mqttc.on_connect = on_connect
mqttc.on_message = on_message
mqttc.connect_async(MQTT_HOST, MQTT_PORT)
mqttc.loop_start()

app = FastAPI(title="Edge API")


@app.get("/health")
def health():
    return {"mqtt_connected": mqttc.is_connected()}


@app.post("/cmd")
def send_cmd(c: Command):
    payload, ok = forward(c, "http")
    return {"sent": payload, "ok": ok}
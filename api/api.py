"""api: nhận lệnh JSON qua HTTP, kiểm tra hợp lệ, gửi xuống ESP qua MQTT."""
import json
import os
from datetime import datetime
from typing import Literal

import paho.mqtt.client as mqtt
from fastapi import FastAPI
from pydantic import BaseModel, Field

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC_CMD = os.getenv("TOPIC_CMD", "cmd/esp")


class Command(BaseModel):
    cmd: Literal["led"]               # chỉ chấp nhận lệnh có trong danh sách
    value: int = Field(ge=0, le=1)    # LED chỉ nhận 0 hoặc 1


mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="api")
mqttc.connect_async(MQTT_HOST, MQTT_PORT)
mqttc.loop_start()

app = FastAPI(title="Edge API")


@app.get("/health")
def health():
    return {"mqtt_connected": mqttc.is_connected()}


@app.post("/cmd")
def send_cmd(c: Command):
    # bỏ dấu cách → {"cmd":"led","value":1}, đúng giao thức firmware
    payload = json.dumps(c.model_dump(), separators=(",", ":"))
    info = mqttc.publish(TOPIC_CMD, payload)
    print(f"{datetime.now():%H:%M:%S}  → {TOPIC_CMD}: {payload}", flush=True)
    return {"sent": payload, "ok": info.rc == mqtt.MQTT_ERR_SUCCESS}
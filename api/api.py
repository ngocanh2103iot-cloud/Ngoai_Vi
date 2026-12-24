"""api: nhận lệnh JSON qua HTTP hoặc từ Cloud (cloud/cmd), kiểm tra hợp lệ, gửi xuống đúng ESP."""
import json
import os
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt
import yaml
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
TOPIC_CLOUD = os.getenv("TOPIC_CLOUD", "cloud/cmd")
TOPIC_META = "meta/commands"
GATEWAY = "gateway"
APP_VERSION = os.getenv("APP_VERSION", "dev")

TYPES = {"int": int, "str": str}
LIMITS = {"int": {"min": int, "max": int}, "str": {"max_len": int, "ascii": bool}}


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


def load_commands(path):
    """Đọc commands.yaml thành ({dev: {lệnh: {tham số: quy tắc}}}, JSON cho meta/commands).

    File hỏng → ({}, {"error": mô tả}): từ chối mọi lệnh.
    """
    try:
        commands = {dev: {cmd: params or {} for cmd, params in (cmds or {}).items()}
                    for dev, cmds in yaml.safe_load(path.read_text(encoding="utf-8")).items()}
        for dev, cmds in commands.items():
            for cmd, params in cmds.items():
                for name, rule in params.items():
                    limits = LIMITS.get(rule.get("type"))
                    if limits is None or any(type(v) is not limits.get(k)
                                             for k, v in rule.items() if k != "type"):
                        raise ValueError(f"{dev}.{cmd}.{name} khai sai: {rule}")
        return commands, json.dumps(commands, ensure_ascii=False)
    except Exception as e:  # sai kiểu nào cũng không được làm api chết hoặc bỏ sót giới hạn
        log(f"LỖI {path.name}: {type(e).__name__}: {e} → từ chối mọi lệnh")
        return {}, json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)


COMMANDS, META = load_commands(Path(__file__).with_name("commands.yaml"))


def check_param(name, value, rule):
    if type(value) is not TYPES[rule["type"]]:   # so đúng kiểu: True không phải int
        raise ValueError(f"{name} phải là {rule['type']}")
    if "min" in rule and value < rule["min"] or "max" in rule and value > rule["max"]:
        raise ValueError(f"{name} ngoài khoảng cho phép")
    if "max_len" in rule and len(value) > rule["max_len"]:
        raise ValueError(f"{name} dài quá {rule['max_len']} ký tự")
    if rule.get("ascii") and not (value.isascii() and value.isprintable()):   # 0x20-0x7E
        raise ValueError(f"{name} chỉ được chứa ký tự ASCII in được")


class Command(BaseModel):
    model_config = ConfigDict(extra="allow")   # tham số của lệnh, kiểm tra theo COMMANDS
    dev: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    cmd: str

    @model_validator(mode="after")
    def check_params(self):
        cmds = COMMANDS.get(self.dev)
        if cmds is None:
            raise ValueError(f"commands.yaml không khai thiết bị {self.dev}")
        rules = cmds.get(self.cmd)
        if rules is None:
            raise ValueError(f"{self.dev} không hỗ trợ lệnh này, chỉ có: {', '.join(cmds)}")
        if self.model_extra.keys() != rules.keys():
            raise ValueError(f"{self.cmd} cần đúng các tham số: {list(rules)}")
        for name, rule in rules.items():
            check_param(name, self.model_extra[name], rule)
        return self


status = {}  # dev → "online"/"offline", lấy từ status/+


def is_online(dev):
    # gateway chết thì status của thiết bị không còn được cập nhật
    return status.get(dev) == "online" and status.get(GATEWAY) == "online"


def esp_payload(c: Command):
    return json.dumps(c.model_dump(exclude={"dev"}), separators=(",", ":"))


def forward(c: Command, source: str):
    """Gửi lệnh đã hợp lệ xuống ESP; trả None nếu thiết bị offline. source = 'http' hoặc 'cloud'."""
    if not is_online(c.dev):
        log(f"[{source}] TỪ CHỐI: {c.dev} đang offline")
        return None
    payload = esp_payload(c)
    info = mqttc.publish(f"cmd/{c.dev}", payload)
    log(f"[{source}] → cmd/{c.dev}: {payload}")
    return payload, info.rc == mqtt.MQTT_ERR_SUCCESS


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code}), nghe {TOPIC_CLOUD}, status/+")
    status.clear()   # broker gửi lại toàn bộ tin retain sau khi subscribe
    client.subscribe([(TOPIC_CLOUD, 0), ("status/+", 0)])
    client.publish(TOPIC_META, META, qos=1, retain=True)   # mỗi lần kết nối: broker nội bộ không lưu tin retain


def on_message(client, userdata, msg):
    if msg.topic.startswith("status/"):
        status[msg.topic.removeprefix("status/")] = msg.payload.decode("utf-8", errors="replace")
        return
    try:
        c = Command.model_validate_json(msg.payload)   # cùng bộ kiểm tra với HTTP
    except ValidationError as e:
        reasons = "; ".join(err["msg"] for err in e.errors())
        log(f"[cloud] TỪ CHỐI {msg.payload!r}: {reasons}")
        return
    forward(c, "cloud")


log(f"api phiên bản {APP_VERSION}")
mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="api")
mqttc.on_connect = on_connect
mqttc.on_message = on_message
mqttc.connect_async(MQTT_HOST, MQTT_PORT)
mqttc.loop_start()

app = FastAPI(title="Edge API")


@app.get("/health")
def health():
    return {"version": APP_VERSION, "mqtt_connected": mqttc.is_connected()}


@app.get("/devices")
def devices():
    return [{"dev": dev, "status": "online" if is_online(dev) else "offline"}
            for dev in sorted(status.copy()) if dev != GATEWAY]


@app.post("/cmd")
def send_cmd(c: Command):
    result = forward(c, "http")
    if result is None:
        raise HTTPException(409, f"{c.dev} đang offline")
    payload, ok = result
    return {"sent": payload, "ok": ok}

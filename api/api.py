"""api: nhận lệnh JSON qua HTTP hoặc từ Cloud (cloud/cmd), kiểm tra hợp lệ, gửi xuống đúng ESP."""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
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


def load_ota(path):
    """Đọc ota.yaml thành (gốc URL release, {dev: project}). File hỏng → không OTA được thiết bị nào."""
    try:
        conf = yaml.safe_load(path.read_text(encoding="utf-8"))
        return conf["base_url"].rstrip("/"), {str(d): str(p) for d, p in conf["projects"].items()}
    except Exception as e:
        log(f"LỖI {path.name}: {type(e).__name__}: {e} → từ chối mọi OTA")
        return "", {}


OTA_BASE_URL, OTA_PROJECTS = load_ota(Path(__file__).with_name("ota.yaml"))
OTA_BUSY_MAX_S = 900   # dài hơn cả lần nạp + xác nhận + rollback; chỉ dùng khi mất tin kết thúc
OTA_FINAL = {"done", "rolled_back", "failed"}
MAX_FIRMWARE = 16 * 1024 * 1024
ota_busy = {}  # dev → time.monotonic() lúc nhận yêu cầu
ota_lock = threading.Lock()


class Ota(BaseModel):
    model_config = ConfigDict(extra="forbid")   # không có chỗ nào để đưa URL vào
    dev: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    version: str = Field(pattern=r"^[0-9][0-9A-Za-z.-]{0,31}$")


class Manifest(BaseModel):
    dev: str
    version: str
    chip: str = Field(pattern=r"^esp[0-9a-z]{2,12}$")
    offset: str = Field(pattern=r"^0x[0-9a-fA-F]{1,8}$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(gt=0, le=MAX_FIRMWARE)
    file: str = Field(pattern=r"^[\w-][\w.-]*\.bin$")   # chỉ tên file: không có "/" nên không ra khỏi release

    @model_validator(mode="after")
    def check_offset(self):
        # ESP8266: một file duy nhất ở 0x0. Chip khác: vùng ứng dụng, căn 64 KB, sau bootloader và bảng phân vùng
        offset = int(self.offset, 16)
        ok = offset == 0 if self.chip == "esp8266" else offset >= 0x10000 and offset % 0x10000 == 0
        if not ok:
            raise ValueError(f"offset {self.offset} không phải vùng ứng dụng của {self.chip}")
        return self


class OtaError(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def fetch(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read(65536)


def ota_job(o: Ota):
    """Tải và kiểm tra manifest của release, trả payload cho ota/<dev>."""
    release = f"{OTA_BASE_URL}/fw-{OTA_PROJECTS[o.dev]}-v{o.version}"
    try:
        m = Manifest.model_validate_json(fetch(f"{release}/manifest.json"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise OtaError(404, f"không có bản phát hành {o.version} cho {o.dev}") from None
        raise OtaError(502, f"GitHub trả lỗi {e.code}") from None
    except OSError as e:
        raise OtaError(502, f"không tải được manifest: {e}") from None
    except ValidationError as e:
        reasons = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors())
        raise OtaError(422, f"manifest không hợp lệ: {reasons}") from None
    if (m.dev, m.version) != (o.dev, o.version):
        raise OtaError(422, f"manifest dành cho {m.dev} bản {m.version}, không phải {o.dev} bản {o.version}")
    return {"url": f"{release}/{m.file}", **m.model_dump(include={"sha256", "size", "offset", "chip", "version"})}


def start_ota(o: Ota, source: str):
    """Kiểm tra rồi publish ota/<dev>. Không được thì báo OtaError."""
    if o.dev not in OTA_PROJECTS:
        raise OtaError(422, f"ota.yaml không khai thiết bị {o.dev}")
    with ota_lock:   # giữ chỗ trước khi tải manifest: hai yêu cầu cùng lúc chỉ một cái qua
        if time.monotonic() - ota_busy.get(o.dev, float("-inf")) < OTA_BUSY_MAX_S:
            raise OtaError(409, f"{o.dev} đang OTA")
        if not is_online(o.dev):
            raise OtaError(409, f"{o.dev} đang offline")
        ota_busy[o.dev] = time.monotonic()
    try:
        job = ota_job(o)
        if not is_online(o.dev):
            raise OtaError(409, f"{o.dev} vừa offline")
        # QoS 0: mất kết nối broker thì báo lỗi ngay, không để dành rồi nạp muộn
        if mqttc.publish(f"ota/{o.dev}", json.dumps(job)).rc != mqtt.MQTT_ERR_SUCCESS:
            raise OtaError(503, "api chưa nối được broker")
    except BaseException:
        ota_busy.pop(o.dev, None)
        raise
    log(f"[{source}] → ota/{o.dev}: {job['url']}")
    return job


def cloud_ota(payload):
    """{"dev":"...","ota":"<version>"} từ cloud/cmd; chạy trong thread riêng vì phải tải manifest."""
    try:
        if payload.keys() != {"dev", "ota"}:
            raise ValueError("chỉ nhận đúng hai trường dev và ota")
        o = Ota(dev=payload["dev"], version=payload["ota"])
    except ValueError as e:   # ValidationError là ValueError
        log(f"[cloud] TỪ CHỐI OTA {payload!r}: {e}")
        return
    try:
        start_ota(o, "cloud")
    except OtaError as e:
        log(f"[cloud] TỪ CHỐI OTA {o.dev} {o.version}: {e}")
        if o.dev not in ota_busy:   # đang có OTA khác thì "failed" sẽ bị hiểu là của lần đang chạy
            mqttc.publish(f"ack/{o.dev}", json.dumps(
                {"ota": "failed", "version": o.version, "detail": str(e)}, ensure_ascii=False))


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
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code}), nghe {TOPIC_CLOUD}, status/+, ack/+")
    status.clear()   # broker gửi lại toàn bộ tin retain sau khi subscribe
    client.subscribe([(TOPIC_CLOUD, 0), ("status/+", 0), ("ack/+", 1)])
    client.publish(TOPIC_META, META, qos=1, retain=True)   # mỗi lần kết nối: broker nội bộ không lưu tin retain


def on_message(client, userdata, msg):
    if msg.topic.startswith("status/"):
        status[msg.topic.removeprefix("status/")] = msg.payload.decode("utf-8", errors="replace")
        return
    try:
        data = json.loads(msg.payload)
    except ValueError:
        data = None    # Command bên dưới sẽ báo lỗi
    if msg.topic.startswith("ack/"):
        # ack của ESP luôn có "ack": ESP không tự kết thúc OTA được
        if isinstance(data, dict) and "ack" not in data and data.get("ota") in OTA_FINAL:
            ota_busy.pop(msg.topic.removeprefix("ack/"), None)
        return
    if isinstance(data, dict) and "ota" in data:
        threading.Thread(target=cloud_ota, args=(data,), daemon=True).start()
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


@app.post("/ota", status_code=202)
def send_ota(o: Ota):
    try:
        return {"dev": o.dev, **start_ota(o, "http")}
    except OtaError as e:
        raise HTTPException(e.code, str(e))

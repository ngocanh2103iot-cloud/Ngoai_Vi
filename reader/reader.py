"""reader: serial gateway, tự nhận nhiều ESP qua USB Serial và nối chúng với MQTT.

Giao thức: docs/protocol.md. Biến môi trường:
  PORT_GLOBS     mẫu cổng cần quét (mặc định /dev/ttyUSB*,/dev/ttyACM*)
  EXTRA_PORTS    cổng thêm, cách nhau dấu phẩy (dùng cho tools/fake_esp.py)
  SCAN_INTERVAL  số giây giữa hai lần quét (mặc định 2)
  BAUD           mặc định 115200
  MQTT_HOST      địa chỉ broker; để trống = chỉ in ra màn hình
  MQTT_PORT      mặc định 1883
"""

import glob
import json
import os
import re
import signal
import sys
import termios
import threading
import time
from datetime import datetime

import paho.mqtt.client as mqtt
import serial


def env_list(name, default):
    return [p.strip() for p in os.getenv(name, default).split(",") if p.strip()]


PORT_GLOBS = env_list("PORT_GLOBS", "/dev/ttyUSB*,/dev/ttyACM*")
EXTRA_PORTS = env_list("EXTRA_PORTS", "")
SCAN_INTERVAL = float(os.getenv("SCAN_INTERVAL", "2"))
BAUD = int(os.getenv("BAUD", "115200"))
MQTT_HOST = os.getenv("MQTT_HOST", "")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

MAX_LINE = 512  # byte, không tính '\n'
MAX_BAD = 3     # số dòng rác liên tiếp thì mở lại cổng
DEV_RE = re.compile(r"[a-z0-9-]{1,32}")
GATEWAY = "gateway"  # status/gateway là của chính reader, ESP không được dùng tên này

devs = {}  # dev → Link đang giữ tên đó
devs_lock = threading.RLock()  # giữ cả khi publish status để online/offline không đảo thứ tự
mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="reader")


def log(msg, port="-", dev=GATEWAY):
    print(f"{datetime.now():%H:%M:%S}  [{port}|{dev or '?'}] {msg}", flush=True)


def _reject_constant(name):
    raise ValueError(f"{name} không phải JSON hợp lệ")


def parse_line(line):
    """Phân loại một dòng: ("data"|"ack", dict), ("text", None) hoặc ("garbage", None)."""
    try:
        data = json.loads(line, parse_constant=_reject_constant)  # chặn NaN/Infinity
    except ValueError:
        # \ufffd = ký tự lỗi khi giải mã sai tốc độ; còn lại là log khởi động của ESP32
        return ("garbage" if "\ufffd" in line else "text"), None
    if not isinstance(data, dict):
        return "text", None
    return ("ack" if "ack" in data else "data"), data


def set_status(dev, state):
    mqttc.publish(f"status/{dev}", state, retain=True)


def identify(link, data):
    """Gán hoặc cập nhật tên thiết bị của cổng theo trường "dev" của dòng vừa nhận."""
    claimed = data.get("dev")
    valid = isinstance(claimed, str) and DEV_RE.fullmatch(claimed) and claimed != GATEWAY
    if not valid and link.dev:
        return  # cổng đã có tên: một dòng thiếu dev (vd ack firmware cũ) không đổi tên
    with devs_lock:
        if not valid:
            name = f"unknown-{link.name}"
        elif devs.get(claimed, link) is link:
            name = claimed
        else:
            name = f"{claimed}-dup-{link.name}"
        if name == link.dev:
            return
        release(link)
        devs[name] = link
        link.dev = name
        set_status(name, "online")
    if not valid:
        link.log(f"CẢNH BÁO: thiếu dev hoặc dev sai ({claimed!r}) → dùng tên dự phòng")
    elif name != claimed:
        link.log(f"CẢNH BÁO: {claimed} đang được cổng khác dùng → đổi tên")
    link.log("online")


def release(link):
    """Bỏ tên thiết bị khỏi cổng và báo offline."""
    with devs_lock:
        if link.dev:
            link.log("offline")
            del devs[link.dev]
            set_status(link.dev, "offline")
            link.dev = None


class Link(threading.Thread):
    """Một cổng serial, chạy trong thread riêng."""

    def __init__(self, path):
        # tên cổng nằm trong topic nên không được chứa "/": /dev/pts/3 → pts-3
        super().__init__(name=path.removeprefix("/dev/").replace("/", "-"), daemon=True)
        self.path = path
        self.dev = None
        self.ser = None
        self.lock = threading.Lock()  # bảo vệ self.ser giữa thread MQTT và thread đọc
        self.stop = threading.Event()

    def log(self, msg):
        log(msg, self.name, self.dev)

    def run(self):
        while not self.stop.is_set():
            delay = 1
            try:
                self.session()
            except (OSError, termios.error) as e:  # SerialException là OSError
                self.log(f"Lỗi serial: {e}")
                delay = 3
            finally:
                with self.lock:
                    self.ser = None
                release(self)
            self.stop.wait(delay)
        self.log("Đã đóng cổng")

    def session(self):
        """Mở cổng và đọc tới khi được yêu cầu dừng, gặp lỗi hoặc nhận quá nhiều rác."""
        with serial.Serial(self.path, BAUD, timeout=1, write_timeout=2) as s:
            self.stop.wait(2)  # chờ chip USB và ESP ổn định sau khi cắm
            s.baudrate = 9600  # đổi qua lại để ép driver gửi lại
            s.baudrate = BAUD  # cấu hình tốc độ xuống chip USB
            s.reset_input_buffer()  # bỏ dữ liệu cũ trong bộ đệm
            with self.lock:
                self.ser = s
            self.log(f"Đã mở cổng @{BAUD}")
            bad = 0
            buf = b""
            while not self.stop.is_set():
                buf += s.readline(MAX_LINE + 1 - len(buf))
                if not buf.endswith(b"\n") and len(buf) <= MAX_LINE:
                    continue  # hết timeout giữa dòng: đợi phần còn lại
                line, buf = buf.decode("utf-8", errors="replace").strip(), b""
                if not line:
                    continue
                bad = 0 if self.handle_line(line) else bad + 1
                if bad >= MAX_BAD:
                    self.log(f"{MAX_BAD} dòng rác liên tiếp → đóng và mở lại cổng")
                    return

    def handle_line(self, line):
        """Trả về False nếu dòng là rác."""
        kind, data = parse_line(line)
        if data is None:
            self.log(f"[{kind}] {line[:120]}")
            return kind != "garbage"
        identify(self, data)
        self.log(line)
        data["ts"] = datetime.now().astimezone().isoformat(timespec="milliseconds")
        data["port"] = self.name
        topic = "ack" if kind == "ack" else "sensor"
        mqttc.publish(f"{topic}/{self.dev}", json.dumps(data, separators=(",", ":")))
        return True

    def send(self, payload):
        with self.lock:
            if self.ser is None:
                self.log("Bỏ lệnh vì cổng chưa mở")
                return
            try:
                self.ser.write(payload + b"\n")
            except OSError as e:
                self.log(f"Ghi lệnh lỗi: {e}")
                return
        self.log(f"→ ESP: {payload.decode('utf-8', errors='replace')}")


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code})")
    set_status(GATEWAY, "online")
    with devs_lock:
        for dev in devs:  # broker có thể vừa khởi động lại và mất tin retain
            set_status(dev, "online")
    client.subscribe([("cmd/+", 0), ("status/+", 0)])


def on_message(client, userdata, msg):
    kind, dev = msg.topic.split("/", 1)
    if kind == "status":
        # "online" retain còn sót từ lần chạy trước mà thiết bị không còn cắm
        if msg.retain and msg.payload == b"online" and dev != GATEWAY:
            with devs_lock:
                if dev not in devs:
                    set_status(dev, "offline")
        return
    with devs_lock:
        link = devs.get(dev)
    if link is None:
        log(f"CẢNH BÁO: thiết bị không kết nối, bỏ lệnh {msg.payload!r}", dev=dev)
        return
    link.send(msg.payload.strip())


def scan_ports():
    paths = [p for g in PORT_GLOBS for p in glob.glob(g)]
    paths += [p for p in EXTRA_PORTS if os.path.exists(p)]
    return {os.path.realpath(p) for p in paths}  # symlink và cổng thật chỉ mở một lần


def main():
    log(f"reader phiên bản {os.getenv('APP_VERSION', 'dev')}, "
        f"quét {PORT_GLOBS + EXTRA_PORTS} mỗi {SCAN_INTERVAL:g}s")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop
    mqttc.on_connect = on_connect
    mqttc.on_message = on_message
    mqttc.will_set(f"status/{GATEWAY}", "offline", retain=True)
    if MQTT_HOST:
        mqttc.connect_async(MQTT_HOST, MQTT_PORT)
        mqttc.loop_start()  # chạy nền, tự kết nối lại nếu broker chưa sẵn sàng
    else:
        log("MQTT_HOST trống → chỉ in ra màn hình")
    links = {}
    try:
        while True:
            found = scan_ports()
            for path, link in list(links.items()):
                if path not in found or not link.is_alive():
                    link.stop.set()
                    del links[path]
            for path in sorted(found - links.keys()):
                links[path] = Link(path)
                links[path].log("Phát hiện cổng mới")
                links[path].start()
            time.sleep(SCAN_INTERVAL)
    finally:
        for link in links.values():
            link.stop.set()
        for link in links.values():
            link.join(timeout=3)
        set_status(GATEWAY, "offline")  # ngắt chủ động thì broker không gửi Last Will
        mqttc.disconnect()
        mqttc.loop_stop()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass

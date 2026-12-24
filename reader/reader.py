"""reader: serial gateway, tự nhận nhiều ESP qua USB Serial và nối chúng với MQTT.

Giao thức: docs/protocol.md. Biến môi trường:
  PORT_GLOBS     mẫu cổng cần quét (mặc định /dev/ttyUSB*,/dev/ttyACM*)
  EXTRA_PORTS    cổng thêm, cách nhau dấu phẩy (dùng cho tools/fake_esp.py)
  ESP_GID        GID nhóm "esp" trên host (mặc định 2000)
  REQUIRE_ESP_GROUP  true (mặc định) = chỉ mở cổng thuộc nhóm esp; false = không kiểm tra
  SCAN_INTERVAL  số giây giữa hai lần quét (mặc định 2)
  OFFLINE_TIMEOUT  số giây không có dòng hợp lệ thì báo offline (mặc định 15)
  STATUS_REFRESH_S  số giây giữa hai lần gửi lại "online" (mặc định 20)
  OTA_HOLD_MAX_S  số giây tối đa nhả một cổng cho flasher (mặc định 300)
  BAUD           mặc định 115200
  MQTT_HOST      địa chỉ broker; để trống = chỉ in ra màn hình
  MQTT_PORT      mặc định 1883
"""

import errno
import glob
import grp
import json
import os
import queue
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
ESP_GID = int(os.getenv("ESP_GID", "2000"))
# chỉ "false" mới tắt: gõ sai thì vẫn kiểm tra
REQUIRE_ESP_GROUP = os.getenv("REQUIRE_ESP_GROUP", "true").strip().lower() != "false"
SCAN_INTERVAL = float(os.getenv("SCAN_INTERVAL", "2"))
OFFLINE_TIMEOUT = float(os.getenv("OFFLINE_TIMEOUT", "15"))
STATUS_REFRESH_S = float(os.getenv("STATUS_REFRESH_S", "20"))
OTA_HOLD_MAX_S = float(os.getenv("OTA_HOLD_MAX_S", "300"))
BAUD = int(os.getenv("BAUD", "115200"))
MQTT_HOST = os.getenv("MQTT_HOST", "")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))

MAX_LINE = 512  # byte, không tính '\n'
MAX_BAD = 3     # số dòng rác liên tiếp thì mở lại cổng
DEV_RE = re.compile(r"[a-z0-9-]{1,32}")
GATEWAY = "gateway"  # status/gateway là của chính reader, ESP không được dùng tên này

devs = {}  # dev → Link đang giữ tên đó
returned = {}  # đường dẫn cổng flasher vừa trả → dev của yêu cầu OTA, chờ dòng hợp lệ đầu tiên
held = {}  # đường dẫn cổng đang nhả cho flasher → (dev, version, hạn trả); chỉ thread chính dùng
ota_inbox = queue.SimpleQueue()  # (dev, việc, payload) từ thread MQTT, xử lý ở vòng quét
devs_lock = threading.RLock()  # giữ cả khi publish status để online/offline không đảo thứ tự
mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="reader")


def log(msg, port="-", dev=GATEWAY):
    tag = f"{port}|{dev or '?'}" if dev != "" else port  # "" = cổng không được mở
    print(f"{datetime.now():%H:%M:%S}  [{tag}] {msg}", flush=True)


def _reject_constant(name):
    raise ValueError(f"{name} không phải JSON hợp lệ")


def parse_line(line):
    """Phân loại một dòng: ("data"|"ack"|"hb", dict), ("text", None) hoặc ("garbage", None)."""
    try:
        data = json.loads(line, parse_constant=_reject_constant)  # chặn NaN/Infinity
    except ValueError:
        # \ufffd = ký tự lỗi khi giải mã sai tốc độ; còn lại là log khởi động của ESP32
        return ("garbage" if "\ufffd" in line else "text"), None
    if not isinstance(data, dict):
        return "text", None
    if "hb" in data:
        return "hb", data
    return ("ack" if "ack" in data else "data"), data


def set_status(dev, state):
    mqttc.publish(f"status/{dev}", state, retain=True)


def set_online(link, online):
    """Đổi trạng thái thiết bị của cổng, chỉ publish khi thật sự thay đổi."""
    with devs_lock:
        if link.online != online:
            link.online = online
            set_status(link.dev, "online" if online else "offline")
            link.log("online" if online else "offline")


def refresh_status():
    """Gửi lại "online" của gateway và mọi thiết bị đang online.

    Tin retain trên Cloud không tự hết hạn: phía xem dựa vào tin mới để biết máy Edge còn nối.
    """
    set_status(GATEWAY, "online")
    with devs_lock:
        for dev, link in devs.items():
            if link.online:
                set_status(dev, "online")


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
        set_online(link, True)
    if not valid:
        link.log(f"CẢNH BÁO: thiếu dev hoặc dev sai ({claimed!r}) → dùng tên dự phòng")
    elif name != claimed:
        link.log(f"CẢNH BÁO: {claimed} đang được cổng khác dùng → đổi tên")


def release(link):
    """Bỏ tên thiết bị khỏi cổng và báo offline."""
    with devs_lock:
        if link.dev:
            set_online(link, False)
            del devs[link.dev]
            link.dev = None
            link.hb_logged = False


def port_name(path):
    # nằm trong topic nên không được chứa "/": /dev/pts/3 → pts-3
    return path.removeprefix("/dev/").replace("/", "-")


class Link(threading.Thread):
    """Một cổng serial, chạy trong thread riêng."""

    def __init__(self, path):
        super().__init__(name=port_name(path), daemon=True)
        self.path = path
        self.dev = None
        self.online = False
        self.last_valid = 0.0  # time.monotonic() của dòng hợp lệ gần nhất
        self.hb_logged = False
        self.ser = None
        self.lock = threading.Lock()  # bảo vệ self.ser giữa thread MQTT và thread đọc
        self.stop = threading.Event()
        self.denied = False  # đã log lỗi thiếu quyền, chưa mở lại được

    def log(self, msg):
        log(msg, self.name, self.dev)

    def close(self):
        """Yêu cầu thread đóng cổng ngay, không đợi hết timeout đọc."""
        self.stop.set()
        with self.lock:
            if self.ser:
                self.ser.cancel_read()

    def run(self):
        while not self.stop.is_set():
            delay = 1
            try:
                self.session()
            except (OSError, termios.error) as e:  # SerialException là OSError
                # pyserial bọc PermissionError thành SerialException, chỉ giữ lại errno
                if e.args[0] not in (errno.EACCES, errno.EPERM):
                    self.log(f"Lỗi serial: {e}")
                elif not self.denied:
                    self.denied = True
                    self.log("không đủ quyền mở cổng (kiểm tra nhóm và mode của cổng), "
                             f"sẽ tự thử lại: {e}")
                delay = 3
            finally:
                release(self)
            self.stop.wait(delay)
        self.log("Đã đóng cổng")

    def session(self):
        """Mở cổng và đọc tới khi được yêu cầu dừng, gặp lỗi hoặc nhận quá nhiều rác."""
        # exclusive: esptool cũng khóa như vậy, nên reader vừa khởi động lại không chen vào lúc flasher đang nạp
        with serial.Serial(self.path, BAUD, timeout=1, write_timeout=2, exclusive=True) as s:
            self.denied = False
            self.stop.wait(2)  # chờ chip USB và ESP ổn định sau khi cắm
            s.baudrate = 9600  # đổi qua lại để ép driver gửi lại
            s.baudrate = BAUD  # cấu hình tốc độ xuống chip USB
            s.reset_input_buffer()  # bỏ dữ liệu cũ trong bộ đệm
            with self.lock:
                self.ser = s
            self.log(f"Đã mở cổng @{BAUD}")
            try:
                self.read_loop(s)
            finally:
                with self.lock:
                    self.ser = None  # trước khi cổng đóng, để thread khác không dùng cổng đã đóng

    def read_loop(self, s):
        bad = 0
        buf = b""
        while not self.stop.is_set():
            self.check_timeout()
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

    def check_timeout(self):
        """Thiết bị im lặng quá lâu: báo offline nhưng vẫn giữ cổng và tên."""
        if self.online and time.monotonic() - self.last_valid > OFFLINE_TIMEOUT:
            self.log(f"không có dòng hợp lệ nào trong {OFFLINE_TIMEOUT:g}s")
            set_online(self, False)

    def handle_line(self, line):
        """Trả về False nếu dòng là rác."""
        kind, data = parse_line(line)
        if data is None:
            self.log(f"[{kind}] {line[:120]}")
            return kind != "garbage"
        self.last_valid = time.monotonic()
        identify(self, data)
        set_online(self, True)
        ota_dev = returned.pop(self.path, None)
        if ota_dev:   # flasher chờ tin này; dev có thể đã đổi theo firmware mới
            mqttc.publish(f"ota/{ota_dev}/alive", json.dumps({"port": self.path, "dev": self.dev}), qos=1)
        if kind == "hb":
            if not self.hb_logged:
                self.hb_logged = True
                self.log("nhận heartbeat (các lần sau không log)")
            return True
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
        for dev, link in devs.items():  # broker có thể vừa khởi động lại và mất tin retain
            set_status(dev, "online" if link.online else "offline")
    client.subscribe([("cmd/+", 0), ("status/+", 0),
                      ("ota/+", 1), ("ota/+/done", 1), ("ota/+/failed", 1)])


def on_message(client, userdata, msg):
    kind, dev = msg.topic.split("/", 1)
    if kind == "status":
        # "online" retain còn sót từ lần chạy trước mà thiết bị không còn cắm
        if msg.retain and msg.payload == b"online" and dev != GATEWAY:
            with devs_lock:
                if dev not in devs:
                    set_status(dev, "offline")
        return
    if kind == "ota":
        dev, _, action = dev.partition("/")
        ota_inbox.put((dev, action, msg.payload))
        return
    with devs_lock:
        link = devs.get(dev)
    if link is None:
        log(f"CẢNH BÁO: thiết bị không kết nối, bỏ lệnh {msg.payload!r}", dev=dev)
        return
    link.send(msg.payload.strip())


def scan_ports():
    """Trả về (tập cổng được phép mở, {cổng bị bỏ qua: gid})."""
    paths = [p for g in PORT_GLOBS for p in glob.glob(g)]
    paths += [p for p in EXTRA_PORTS if os.path.exists(p)]
    allowed, skipped = set(), {}
    for path in {os.path.realpath(p) for p in paths}:  # symlink và cổng thật chỉ mở một lần
        try:
            gid = os.stat(path).st_gid
        except OSError:
            continue  # vừa bị rút
        if not REQUIRE_ESP_GROUP or gid == ESP_GID:
            allowed.add(path)
        else:
            skipped[path] = gid
    return allowed, skipped


def group_name(gid):
    try:
        return grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def scan(links, skipped):
    """Một lần quét: đóng cổng mất hoặc bị thu hồi, mở cổng mới. Cập nhật links và skipped."""
    allowed, now_skipped = scan_ports()
    for path, gid in sorted(now_skipped.items()):
        if path in links:
            links[path].log("quyền bị thu hồi (không còn thuộc nhóm esp) → đóng cổng")
        elif skipped.get(path) != gid:
            log(f"bỏ qua: cổng thuộc nhóm {group_name(gid)}, không phải esp",
                port_name(path), dev="")
    skipped.clear()
    skipped.update(now_skipped)
    for path, link in list(links.items()):
        if path not in allowed or not link.is_alive():
            link.close()
            del links[path]
    for path in sorted(allowed - links.keys() - held.keys()):
        links[path] = Link(path)
        links[path].log("Phát hiện cổng mới")
        links[path].start()


def ota_failed(dev, version, detail):
    log(f"OTA lỗi: {detail}", dev=dev)
    mqttc.publish(f"ack/{dev}", json.dumps({"ota": "failed", "version": version, "detail": detail},
                                           ensure_ascii=False))


def handover(links, dev, payload):
    """Đóng cổng của dev và báo cho flasher. Chỉ báo sau khi cổng đã đóng thật."""
    try:
        job = json.loads(payload)
        version, port = job["version"], job.get("port")
    except (ValueError, KeyError, TypeError, AttributeError):
        log(f"bỏ qua yêu cầu OTA sai định dạng: {payload!r}", dev=dev)
        return
    if any(d == dev for d, _, _ in held.values()):
        log("bỏ qua yêu cầu OTA: cổng đang nhả cho flasher", dev=dev)
        return
    with devs_lock:
        link = devs.get(dev)
        if link is None and isinstance(port, str) and port in links:
            # rollback: firmware mới không chạy nên cổng chưa có tên, flasher chỉ ra cổng vừa nạp
            if links[port].dev is None or links[port].dev.startswith("unknown-"):
                link = links[port]
    if link is None or links.get(link.path) is not link:
        ota_failed(dev, version, "reader không tìm thấy cổng của thiết bị")
        return
    link.log("nhả cổng cho flasher")
    link.close()
    link.join(5)
    if link.is_alive():
        ota_failed(dev, version, "reader không đóng được cổng")   # lần quét sau sẽ mở lại
        return
    del links[link.path]
    held[link.path] = dev, version, time.monotonic() + OTA_HOLD_MAX_S
    mqttc.publish(f"ota/{dev}/released",
                  json.dumps({"port": link.path, "hold_s": OTA_HOLD_MAX_S}), qos=1)


def handle_ota(links):
    """Nhả cổng cho flasher và lấy lại cổng. Chạy trước scan() để scan() mở lại cổng vừa trả."""
    while not ota_inbox.empty():
        dev, action, payload = ota_inbox.get()
        if not action:
            handover(links, dev, payload)
            continue
        for path in [p for p, (d, _, _) in held.items() if d == dev]:
            del held[path]
            returned[path] = dev
            log(f"flasher trả cổng ({action})", port_name(path), dev)
    for path, (dev, version, deadline) in list(held.items()):
        if time.monotonic() > deadline:
            del held[path]
            ota_failed(dev, version, f"quá {OTA_HOLD_MAX_S:g}s flasher không trả cổng, reader tự lấy lại")


def main():
    log(f"reader phiên bản {os.getenv('APP_VERSION', 'dev')}, "
        f"quét {PORT_GLOBS + EXTRA_PORTS} mỗi {SCAN_INTERVAL:g}s, "
        f"ESP_GID={ESP_GID}, REQUIRE_ESP_GROUP={str(REQUIRE_ESP_GROUP).lower()}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # docker stop
    mqttc.on_connect = on_connect
    mqttc.on_message = on_message
    mqttc.will_set(f"status/{GATEWAY}", "offline", retain=True)
    if MQTT_HOST:
        mqttc.connect_async(MQTT_HOST, MQTT_PORT)
        mqttc.loop_start()  # chạy nền, tự kết nối lại nếu broker chưa sẵn sàng
    else:
        log("MQTT_HOST trống → chỉ in ra màn hình")
    links, skipped = {}, {}
    try:
        scan(links, skipped)
        log(f"Lần quét đầu: được phép {[port_name(p) for p in sorted(links)]}, "
            f"bỏ qua {[port_name(p) for p in sorted(skipped)]}")
        refreshed = time.monotonic()
        while True:
            time.sleep(SCAN_INTERVAL)
            handle_ota(links)
            scan(links, skipped)
            if time.monotonic() - refreshed >= STATUS_REFRESH_S:
                refreshed = time.monotonic()
                refresh_status()
    finally:
        for link in links.values():
            link.close()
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

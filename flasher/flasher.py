"""flasher: nạp firmware ESP qua cổng serial mà reader đã nhả (docs/protocol.md, mục OTA).

Biến môi trường:
  OTA_CONFIRM_S  số giây chờ thiết bị online lại sau khi nạp (mặc định 30)
  OTA_BAUD       tốc độ nạp (mặc định 460800, như PlatformIO dùng cho esp32dev)
  MQTT_HOST, MQTT_PORT
"""
import hashlib
import json
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import suppress
from datetime import datetime
from pathlib import Path

import paho.mqtt.client as mqtt
import serial

MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
OTA_CONFIRM_S = float(os.getenv("OTA_CONFIRM_S", "30"))
OTA_BAUD = os.getenv("OTA_BAUD", "460800")
RELEASE_WAIT_S = 20   # chờ reader nhả cổng: một nhịp quét (2 s) + đóng cổng (tối đa 5 s) + dự phòng
MARGIN_S = 10         # xong trước hạn của reader ngần này giây, để không bao giờ hai bên cùng mở cổng
MIN_FLASH_S = 120     # còn ít hơn thì không bắt đầu ghi: phải đủ cho cả ghi lẫn khôi phục
SECTOR = 4096

specs = {}  # dev → yêu cầu mới nhất, chờ reader nhả cổng; chỉ thread MQTT dùng
jobs = {}   # dev → Job đang chạy
jobs_lock = threading.Lock()
stopping = threading.Event()
mqttc = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="flasher")


def log(msg):
    print(f"{datetime.now():%H:%M:%S}  {msg}", flush=True)


class OtaError(Exception):
    pass


class Job(threading.Thread):
    """Một lần OTA. Chỉ chạm vào self.port trong lúc reader đang nhả cổng (giữa released và give_back)."""

    def __init__(self, dev, spec):
        super().__init__(name=dev, daemon=True)
        self.dev = dev
        self.url, self.sha256 = spec["url"], spec["sha256"]
        self.size, self.offset = int(spec["size"]), int(spec["offset"], 16)
        self.chip, self.version = spec["chip"], spec["version"]
        self.released = queue.Queue()     # payload của ota/<dev>/released
        self.confirming = threading.Event()
        self.online = threading.Event()
        self.port = None
        self.deadline = 0.0
        self.holding = False              # reader đang nhả cổng cho mình

    def report(self, state, detail=""):
        log(f"[{self.dev}] {state} {self.version} {detail}")
        mqttc.publish(f"ack/{self.dev}", json.dumps(
            {"ota": state, "version": self.version, "detail": detail}, ensure_ascii=False), qos=1)

    def wait_released(self):
        try:
            data = self.released.get(timeout=RELEASE_WAIT_S)
        except queue.Empty:
            raise OtaError("reader không nhả cổng") from None
        self.holding = True
        self.port = data["port"]
        self.deadline = time.monotonic() + data["hold_s"] - MARGIN_S

    def give_back(self, result):
        """Trả cổng cho reader; result = "done" hoặc "failed"."""
        if self.holding:
            self.holding = False
            mqttc.publish(f"ota/{self.dev}/{result}", json.dumps({"version": self.version}), qos=1)

    def left(self):
        return self.deadline - time.monotonic()

    def esptool(self, *args, timeout):
        assert self.holding, "cổng chưa được reader nhả"
        cmd = [sys.executable, "-m", "esptool", "--chip", self.chip, "--port", self.port, "--baud", OTA_BAUD,
               "--before", "default-reset", "--after", "hard-reset", *map(str, args)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=max(timeout, 0))
        except subprocess.TimeoutExpired:
            raise OtaError(f"esptool {args[0]} quá {timeout:.0f}s") from None
        if r.returncode:
            log(f"[{self.dev}] esptool {args[0]}:\n{r.stdout}{r.stderr}")
            # sau dòng lỗi esptool còn in thêm dòng gợi ý
            errors = [line for line in (r.stdout + r.stderr).splitlines() if "error" in line.lower()]
            raise OtaError(f"esptool {args[0]}: {errors[-1][:200] if errors else f'mã {r.returncode}'}")

    def write(self, path, timeout):
        # write-flash tự đọc lại và so hash; chỉ xóa các sector sẽ ghi
        self.esptool("write-flash", hex(self.offset), path, timeout=timeout)

    def reset_esp(self):
        """esptool lỗi có thể để ESP nằm lại trong bootloader: kéo EN để chạy lại firmware đang có."""
        with suppress(OSError), serial.Serial(self.port) as s:
            s.dtr = False     # GPIO0 cao
            s.rts = True      # EN thấp
            time.sleep(0.1)
            s.rts = False

    def download(self, path):
        digest, size = hashlib.sha256(), 0
        with urllib.request.urlopen(self.url, timeout=20) as r, open(path, "wb") as f:
            while chunk := r.read(65536):
                size += len(chunk)
                if size > self.size:
                    break
                if self.left() < MIN_FLASH_S:
                    raise OtaError("tải firmware quá chậm")
                digest.update(chunk)
                f.write(chunk)
        self.report("verifying")
        if size != self.size:
            raise OtaError(f"sai kích thước file, manifest ghi {self.size} byte")
        if digest.hexdigest() != self.sha256:
            raise OtaError("sai sha256")

    def wait_online(self):
        self.online.clear()
        self.confirming.set()
        return self.online.wait(OTA_CONFIRM_S)

    def run(self):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                self.run_ota(Path(tmp) / "new.bin", Path(tmp) / "backup.bin")
        except Exception as e:   # lỗi nào cũng phải trả cổng và báo ra ngoài
            self.give_back("failed")
            self.report("failed", str(e) or type(e).__name__)
        finally:
            with jobs_lock:
                del jobs[self.dev]

    def run_ota(self, new, backup):
        self.wait_released()     # đã có sẵn: Job chỉ được tạo khi reader nhả cổng
        self.report("downloading")
        self.download(new)
        self.report("backup")
        try:
            self.esptool("read-flash", hex(self.offset), -(-self.size // SECTOR) * SECTOR, backup,
                         timeout=self.left() - MIN_FLASH_S)
        except OtaError:
            self.reset_esp()     # chưa ghi gì, firmware cũ còn nguyên
            raise
        if self.left() < MIN_FLASH_S:
            self.reset_esp()
            raise OtaError("không còn đủ thời gian để ghi an toàn")
        self.report("flashing")
        try:
            self.write(new, self.left() / 2)      # nửa còn lại dành cho khôi phục
        except OtaError as e:
            self.restore(backup, f"ghi lỗi ({e})")
            return
        self.report("rebooting")
        self.give_back("done")
        if self.wait_online():
            self.report("done")
            return
        self.confirming.clear()
        # firmware mới không lên tiếng: xin lại đúng cổng vừa nạp
        mqttc.publish(f"ota/{self.dev}", json.dumps({"version": self.version, "port": self.port, "rollback": True}))
        try:
            self.wait_released()
        except OtaError as e:
            raise OtaError(f"không thấy online sau {OTA_CONFIRM_S:g}s và không khôi phục được: {e}") from None
        self.restore(backup, f"không thấy online sau {OTA_CONFIRM_S:g}s")

    def restore(self, backup, reason):
        try:
            self.write(backup, self.left())
        except OtaError as e:
            raise OtaError(f"{reason}; khôi phục bản cũ cũng lỗi, cần nạp bằng dây: {e}") from None
        self.give_back("failed")
        back = "thiết bị đã online lại" if self.wait_online() else "chưa thấy thiết bị online lại"
        self.report("rolled_back", f"{reason}; đã nạp lại bản cũ, {back}")


def on_connect(client, userdata, flags, reason_code, properties):
    log(f"MQTT kết nối {MQTT_HOST}:{MQTT_PORT} ({reason_code})")
    client.subscribe([("ota/+", 1), ("ota/+/released", 1), ("sensor/+", 0), ("status/+", 0)])


def on_message(client, userdata, msg):
    kind, dev, *action = msg.topic.split("/")
    with jobs_lock:
        job = jobs.get(dev)
    if kind != "ota":
        # tin retain là trạng thái cũ, không chứng minh firmware mới đang chạy
        if job and job.confirming.is_set() and not msg.retain and (kind == "sensor" or msg.payload == b"online"):
            job.online.set()
        return
    try:
        data = json.loads(msg.payload)
        if not action:
            if not data.get("rollback"):   # rollback là yêu cầu do chính flasher gửi cho reader
                specs[dev] = data
            return
        released = {"port": str(data["port"]), "hold_s": float(data["hold_s"])}
        if job is None:
            spec = specs.pop(dev, None)
            if spec is None or stopping.is_set():
                raise ValueError("không có yêu cầu OTA nào đang chờ hoặc flasher đang tắt")
            job = Job(dev, spec)
            with jobs_lock:
                jobs[dev] = job
            job.start()
        job.released.put(released)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        log(f"[{dev}] bỏ qua {msg.topic}: {type(e).__name__}: {e}")
        if action:   # không dùng tới thì trả cổng ngay, đừng để reader đợi hết hạn
            client.publish(f"ota/{dev}/failed", "{}", qos=1)


def main():
    log(f"flasher phiên bản {os.getenv('APP_VERSION', 'dev')}, OTA_CONFIRM_S={OTA_CONFIRM_S:g}")
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    signal.signal(signal.SIGINT, lambda *_: stopping.set())
    mqttc.on_connect = on_connect
    mqttc.on_message = on_message
    mqttc.connect_async(MQTT_HOST, MQTT_PORT)
    mqttc.loop_start()
    stopping.wait()
    for job in list(jobs.values()):   # dừng giữa lúc ghi sẽ làm hỏng firmware trên ESP
        log(f"[{job.dev}] chờ OTA xong rồi mới tắt")
        job.join()
    mqttc.disconnect()
    mqttc.loop_stop()


if __name__ == "__main__":
    main()

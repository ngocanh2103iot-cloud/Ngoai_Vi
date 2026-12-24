import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

import flasher

DEV, PORT = "quoc-dht", "/dev/ttyUSB7"


def image(chip_id=0):
    """Ảnh ESP tối thiểu: header 8 byte, header mở rộng 16 byte (mã chip ở byte 12), rồi dữ liệu."""
    return b"\xe9\x01\x02\x20" + bytes(4) + b"\xee\0\0\0" + chip_id.to_bytes(2, "little") + bytes(10) + b"new" * 3000


FIRMWARE = image()
ESP8266 = b"\xe9\x01\x02\x40" + bytes(4) + (0x4010F000).to_bytes(4, "little") + b"\x68\x0d\0\0" + b"new" * 3000


@pytest.fixture
def ota(monkeypatch, tmp_path):
    """MQTT, esptool và cổng giả. ns.log ghi theo thứ tự: tin đã publish và lệnh esptool đã chạy."""
    source = tmp_path / "fw.bin"
    source.write_bytes(FIRMWARE)
    ns = SimpleNamespace(log=[], held=False, alive=[DEV], chip="ESP32", fail={}, written=[], bauds=[], release=True, left=None)
    ns.spec = {"url": source.as_uri(), "sha256": hashlib.sha256(FIRMWARE).hexdigest(), "size": len(FIRMWARE),
               "version": "upload-1"}

    def deliver(topic, data, retain=False):
        payload = data if isinstance(data, bytes) else json.dumps(data).encode()
        flasher.on_message(flasher.mqttc, None, SimpleNamespace(topic=topic, payload=payload, retain=retain))
    ns.deliver = deliver

    def set_file(data):
        source.write_bytes(data)
        ns.spec.update(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    ns.set_file = set_file

    def publish(topic, payload, qos=0):
        data = json.loads(payload)
        ns.log.append((topic, data))
        if topic == f"ota/{DEV}":                  # như reader: rollback → nhả lại cổng
            deliver(topic, data)
            if ns.release:
                released()
        elif topic.startswith("ota/"):             # done/failed → reader lấy lại cổng
            ns.held = False

    def released():
        ns.held = True
        deliver(f"ota/{DEV}/released", {"port": PORT, "hold_s": 300})
    ns.released = released

    def run(cmd, timeout, **kwargs):
        assert ns.held, "esptool mở cổng khi reader chưa nhả"
        assert cmd[cmd.index("--port") + 1] == PORT and timeout > 0
        name = next(a for a in cmd if a in ("read-flash", "write-flash", "chip-id"))
        args = cmd[cmd.index(name) + 1:]
        ns.log.append((name, args[:-1]))
        ns.bauds.append((name, cmd[cmd.index("--baud") + 1]))
        error = ns.fail.get(name, []).pop(0) if ns.fail.get(name) else None
        if error == "timeout":
            raise subprocess.TimeoutExpired(cmd, timeout)
        if error:
            return SimpleNamespace(returncode=2, stdout="", stderr=f"ERROR: {error}\nFor troubleshooting steps visit: x")
        if name == "chip-id":
            assert cmd[cmd.index("--chip") + 1] == "auto"
            return SimpleNamespace(returncode=0, stdout=f"Connected to {ns.chip} on {PORT}:\nChip type: x\n", stderr="")
        assert cmd[cmd.index("--chip") + 1] == ns.chip.lower().replace("-", "")
        if name == "read-flash":
            open(args[-1], "wb").write(b"old")
        else:
            ns.written.append(open(args[-1], "rb").read())
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def wait_alive(job):                           # thay cho chờ OTA_CONFIRM_S giây
        assert not ns.held and not job.alive.is_set()
        deliver(f"ota/{DEV}/alive", {"port": "/dev/ttyUSB0", "dev": DEV})     # cổng khác không được tính
        assert not job.alive.is_set()
        name = ns.alive.pop(0)
        if name:
            deliver(f"ota/{DEV}/alive", {"port": PORT, "dev": name})
        return job.alive.is_set()

    monkeypatch.setattr(flasher, "jobs", {})
    monkeypatch.setattr(flasher, "specs", {})
    monkeypatch.setattr(flasher, "RELEASE_WAIT_S", 0.2)
    monkeypatch.setattr(flasher, "RETRY_WAIT_S", 0)
    monkeypatch.setattr(flasher.mqttc, "publish", publish)
    monkeypatch.setattr(flasher.subprocess, "run", run)
    monkeypatch.setattr(flasher.Job, "reset_esp", lambda job: ns.log.append(("reset", ns.held)))
    monkeypatch.setattr(flasher.Job, "wait_alive", wait_alive)

    def go():
        deliver(f"ota/{DEV}", ns.spec)
        assert ns.log == [] and flasher.jobs == {}          # chưa nhả cổng thì chưa làm gì
        released()
        job = flasher.jobs.get(DEV)
        if job:
            job.join(5)
        assert flasher.jobs == {} and not ns.held
    ns.go = go
    ns.states = lambda: [d["ota"] for t, d in ns.log if t == f"ack/{DEV}"]
    ns.names = lambda: [t for t, _ in ns.log]
    ns.detail = lambda: ns.log[-1][1]["detail"]
    return ns


def test_success(ota):
    ota.go()
    assert ota.states() == ["downloading", "verifying", "backup", "flashing", "rebooting", "done"]
    assert ota.written == [FIRMWARE]
    assert ("read-flash", ["0x10000", "12288"]) in ota.log      # 9024 byte → 3 sector
    assert ("write-flash", ["0x10000"]) in ota.log
    assert ota.detail() == ""
    assert not any("erase" in name for name in ota.names())
    assert ota.names().index("write-flash") < ota.names().index(f"ota/{DEV}/done")


@pytest.mark.parametrize("change,detail", [
    ({"sha256": "0" * 64}, "sha256"), ({"size": len(FIRMWARE) + 1}, "kích thước"), ({"size": 100}, "kích thước"),
    ({"url": "file:///khong/co"}, ""),
])
def test_bad_download_never_touches_port(ota, change, detail):
    ota.spec.update(change)
    ota.go()
    assert ota.states()[-1] == "failed" and detail in ota.detail()
    assert not {"chip-id", "read-flash", "write-flash", "reset"} & set(ota.names())
    assert f"ota/{DEV}/failed" in ota.names()


def test_backup_error_does_not_write(ota):
    ota.fail = {"read-flash": ["Packet content transfer stopped"] * 3}
    ota.go()
    assert ota.states()[-1] == "failed" and "transfer stopped" in ota.detail() and "3 lần" in ota.detail()
    assert ota.names().count("read-flash") == 3 and "write-flash" not in ota.names()
    assert ota.names().count(f"ota/{DEV}/failed") == 1
    assert ota.written == [] and ("reset", True) in ota.log     # chạy lại firmware cũ khi còn giữ cổng


@pytest.mark.parametrize("error", ["serial noise", "timeout"])
def test_write_error_restores_while_holding(ota, error):
    ota.fail = {"write-flash": [error] * 3}
    ota.go()
    assert ota.written == [b"old"] and ota.states()[-1] == "rolled_back"
    assert ota.names().count(f"ota/{DEV}") == 0                 # không cần xin lại cổng


def test_silent_port_rolls_back(ota):
    ota.alive = [None, DEV]
    ota.go()
    assert ota.written == [FIRMWARE, b"old"]
    assert ota.states()[-2:] == ["rebooting", "rolled_back"]
    names = ota.names()
    second_write = len(names) - 1 - names[::-1].index("write-flash")
    assert names.index(f"ota/{DEV}/done") < names.index(f"ota/{DEV}") < second_write
    request = dict(ota.log)[f"ota/{DEV}"]
    assert request == {"version": "upload-1", "port": PORT, "rollback": True}


def test_rollback_without_release_does_not_open_port(ota):
    ota.alive, ota.release = [None], False
    ota.go()
    assert ota.written == [FIRMWARE] and ota.states()[-1] == "failed"
    assert "không khôi phục được" in ota.detail()


def test_restore_error_is_reported(ota):
    ota.fail = {"write-flash": ["a"] * 6}
    ota.go()
    assert ota.states()[-1] == "failed" and "nạp bằng dây" in ota.detail()


def test_not_enough_time_does_not_write(ota, monkeypatch):
    monkeypatch.setattr(flasher, "MIN_FLASH_S", 1000)
    ota.go()
    assert ota.written == [] and ota.states()[-1] == "failed"


def test_released_without_request_is_given_back(ota):
    ota.released()
    ota.deliver(f"ota/{DEV}", {"version": "1.1"})               # thiếu trường
    ota.released()
    assert ota.names() == [f"ota/{DEV}/failed"] * 2 and flasher.jobs == {}


def test_second_request_ignored_while_running(ota):
    # reader không nhả lần hai; yêu cầu lặp chỉ nằm chờ, không tạo job mới
    job = flasher.jobs[DEV] = SimpleNamespace()
    ota.deliver(f"ota/{DEV}", ota.spec)
    assert flasher.jobs == {DEV: job} and ota.log == []


def test_esptool_refuses_without_holding():
    job = flasher.Job("a", {"url": "", "sha256": "", "size": 1, "version": "1"})
    with pytest.raises(AssertionError):
        job.esptool("read-flash", timeout=1)


def test_new_dev_name_is_success(ota):
    ota.alive = ["esp-lcd"]
    ota.go()
    assert ota.states()[-1] == "done" and "esp-lcd" in ota.detail()
    assert ota.written == [FIRMWARE]                            # không rollback


def test_late_line_while_asking_port_back_is_success(ota, monkeypatch):
    ota.alive, ota.release = [None], False
    wait_released = flasher.Job.wait_released

    def late(job):
        if job.holding is False and job.port:                   # lần xin lại cổng
            ota.deliver(f"ota/{DEV}/alive", {"port": PORT, "dev": "esp-lcd"})
        wait_released(job)
    monkeypatch.setattr(flasher.Job, "wait_released", late)
    ota.go()
    assert ota.states()[-1] == "done" and "esp-lcd" in ota.detail()


@pytest.mark.parametrize("chip,data,offset", [
    ("ESP32", FIRMWARE, "0x10000"), ("ESP32-S3", image(9), "0x10000"), ("ESP8266", ESP8266, "0x0"),
])
def test_detects_chip_and_offset(ota, chip, data, offset):
    ota.chip = chip
    ota.set_file(data)
    ota.go()
    assert ota.states()[-1] == "done" and ota.written == [data]
    assert ota.names().index("chip-id") < ota.names().index("read-flash")
    assert ("write-flash", [offset]) in ota.log


@pytest.mark.parametrize("chip,data", [
    ("ESP32", image(9)), ("ESP32-S3", FIRMWARE), ("ESP32", ESP8266), ("ESP8266", FIRMWARE), ("ESP32", image(999)),
])
def test_wrong_chip_does_not_write(ota, chip, data):
    ota.chip = chip
    ota.set_file(data)
    ota.go()
    assert ota.states()[-1] == "failed" and "chip" in ota.detail()
    assert not {"read-flash", "write-flash"} & set(ota.names())


@pytest.mark.parametrize("data", [b"\xaa" + FIRMWARE[1:], b"\xe9" * 23, b"\x7fELF" * 10])
def test_not_an_image_never_touches_port(ota, data):
    ota.set_file(data)
    ota.go()
    assert ota.states()[-1] == "failed" and "0xE9" in ota.detail()
    assert not {"chip-id", "read-flash", "write-flash", "reset"} & set(ota.names())


def test_chip_detection_error_restarts_old_firmware(ota):
    ota.fail = {"chip-id": ["No serial data received."] * 3}
    ota.go()
    assert ota.states()[-1] == "failed" and ("reset", True) in ota.log and ota.written == []


def test_image_chips_match_esptool():
    from esptool.targets import CHIP_DEFS
    ids = {getattr(chip, "IMAGE_CHIP_ID", None): name for name, chip in CHIP_DEFS.items()}
    del ids[None]                                               # esp8266
    assert flasher.IMAGE_CHIPS == ids


@pytest.mark.parametrize("baud,expected", [(460800, ["460800", "115200", "115200"]), (57600, ["57600"] * 3)])
def test_retry_lowers_baud(ota, monkeypatch, baud, expected):
    monkeypatch.setattr(flasher, "FLASH_BAUD", baud)
    waits = []
    monkeypatch.setattr(flasher, "RETRY_WAIT_S", 0.01)
    monkeypatch.setattr(flasher.time, "sleep", waits.append)
    ota.fail = {name: ["Invalid head of packet (0xFF)"] * 2 for name in ("read-flash", "write-flash")}
    ota.go()
    assert ota.states()[-1] == "done" and ota.written == [FIRMWARE]
    for name in ("read-flash", "write-flash"):
        assert [b for n, b in ota.bauds if n == name] == expected
    assert waits == [0.01] * 4


def test_retry_stops_when_time_is_up(ota, monkeypatch):
    monkeypatch.setattr(flasher, "RETRY_WAIT_S", 1000)          # không còn đủ thời gian cho lượt nữa
    ota.fail = {"read-flash": ["x"]}
    ota.go()
    assert ota.names().count("read-flash") == 1 and ota.states()[-1] == "failed" and ota.written == []


def test_logs_full_esptool_command(ota, capsys):
    ota.go()
    out = capsys.readouterr().out
    common = f"--port {PORT} --baud 115200 --before default-reset --after hard-reset"
    assert f"INFO chạy: esptool --chip auto {common} chip-id\n" in out
    assert f"INFO chạy: esptool --chip esp32 {common} read-flash 0x10000 12288 /" in out
    assert f"INFO chạy: esptool --chip esp32 {common} write-flash 0x10000 /" in out

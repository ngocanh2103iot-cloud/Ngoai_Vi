import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

import flasher

DEV, PORT = "quoc-dht", "/dev/ttyUSB7"
FIRMWARE = b"\xe9" + b"new" * 3000


@pytest.fixture
def ota(monkeypatch, tmp_path):
    """MQTT, esptool và cổng giả. ns.log ghi theo thứ tự: tin đã publish và lệnh esptool đã chạy."""
    source = tmp_path / "fw.bin"
    source.write_bytes(FIRMWARE)
    ns = SimpleNamespace(log=[], held=False, online=[True], fail={}, written=[], release=True, left=None)
    ns.spec = {"url": source.as_uri(), "sha256": hashlib.sha256(FIRMWARE).hexdigest(), "size": len(FIRMWARE),
               "offset": "0x10000", "chip": "esp32", "version": "1.1"}

    def deliver(topic, data, retain=False):
        payload = data if isinstance(data, bytes) else json.dumps(data).encode()
        flasher.on_message(flasher.mqttc, None, SimpleNamespace(topic=topic, payload=payload, retain=retain))
    ns.deliver = deliver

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
        name = next(a for a in cmd if a in ("read-flash", "write-flash"))
        args = cmd[cmd.index(name) + 1:]
        ns.log.append((name, args[:-1]))
        error = ns.fail.get(name, []).pop(0) if ns.fail.get(name) else None
        if error == "timeout":
            raise subprocess.TimeoutExpired(cmd, timeout)
        if error:
            return SimpleNamespace(returncode=2, stdout="", stderr=f"ERROR: {error}\nFor troubleshooting steps visit: x")
        if name == "read-flash":
            open(args[-1], "wb").write(b"old")
        else:
            ns.written.append(open(args[-1], "rb").read())
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def confirm(timeout):                          # thay cho chờ OTA_CONFIRM_S giây
        job = flasher.jobs[DEV]
        job.online.clear()
        deliver(f"status/{DEV}", b"online", retain=True)    # tin retain cũ không được tính
        deliver(f"status/{DEV}", b"offline")
        assert not job.online.is_set()
        if ns.online.pop(0):
            deliver(f"sensor/{DEV}", {"temp": 1})
        return job.online.is_set()

    monkeypatch.setattr(flasher, "jobs", {})
    monkeypatch.setattr(flasher, "specs", {})
    monkeypatch.setattr(flasher, "RELEASE_WAIT_S", 0.2)
    monkeypatch.setattr(flasher.mqttc, "publish", publish)
    monkeypatch.setattr(flasher.subprocess, "run", run)
    monkeypatch.setattr(flasher.Job, "reset_esp", lambda job: ns.log.append(("reset", ns.held)))

    def wait_online(job):
        job.confirming.set()
        return confirm(None)
    monkeypatch.setattr(flasher.Job, "wait_online", wait_online)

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
    assert ("read-flash", ["0x10000", "12288"]) in ota.log      # 9001 byte → 3 sector
    assert ("write-flash", ["0x10000"]) in ota.log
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
    assert not {"read-flash", "write-flash", "reset"} & set(ota.names())
    assert f"ota/{DEV}/failed" in ota.names()


def test_backup_error_does_not_write(ota):
    ota.fail = {"read-flash": ["This chip is ESP32-S3, not ESP32"]}
    ota.go()
    assert ota.states()[-1] == "failed" and "ESP32-S3" in ota.detail()
    assert ota.written == [] and ("reset", True) in ota.log     # chạy lại firmware cũ khi còn giữ cổng


@pytest.mark.parametrize("error", ["serial noise", "timeout"])
def test_write_error_restores_while_holding(ota, error):
    ota.fail = {"write-flash": [error]}
    ota.go()
    assert ota.written == [b"old"] and ota.states()[-1] == "rolled_back"
    assert ota.names().count(f"ota/{DEV}") == 0                 # không cần xin lại cổng


def test_not_online_rolls_back(ota):
    ota.online = [False, True]
    ota.go()
    assert ota.written == [FIRMWARE, b"old"]
    assert ota.states()[-2:] == ["rebooting", "rolled_back"]
    names = ota.names()
    second_write = len(names) - 1 - names[::-1].index("write-flash")
    assert names.index(f"ota/{DEV}/done") < names.index(f"ota/{DEV}") < second_write
    request = dict(ota.log)[f"ota/{DEV}"]
    assert request == {"version": "1.1", "port": PORT, "rollback": True}


def test_rollback_without_release_does_not_open_port(ota):
    ota.online, ota.release = [False], False
    ota.go()
    assert ota.written == [FIRMWARE] and ota.states()[-1] == "failed"
    assert "không khôi phục được" in ota.detail()


def test_restore_error_is_reported(ota):
    ota.fail = {"write-flash": ["a", "b"]}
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
    job = flasher.jobs[DEV] = SimpleNamespace(confirming=SimpleNamespace(is_set=lambda: False))
    ota.deliver(f"ota/{DEV}", ota.spec)
    assert flasher.jobs == {DEV: job} and ota.log == []


def test_esptool_refuses_without_holding():
    job = flasher.Job("a", {"url": "", "sha256": "", "size": 1, "offset": "0x0", "chip": "esp8266", "version": "1"})
    with pytest.raises(AssertionError):
        job.esptool("read-flash", timeout=1)

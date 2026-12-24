import base64
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

import api

http = TestClient(api.app)


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(api, "status", {"gateway": "online", "esp-dht": "online", "esp-adc": "offline"})
    monkeypatch.setattr(api.mqttc, "publish",
                        lambda topic, payload: out.append((topic, payload)) or SimpleNamespace(rc=0))
    return out


@pytest.mark.parametrize("cmd,payload", [
    ({"dev": "esp-dht", "cmd": "led", "value": 1}, '{"cmd":"led","value":1}'),
    ({"dev": "esp-lcd", "cmd": "text", "line": 1, "value": "x" * 16},
     '{"cmd":"text","line":1,"value":"' + "x" * 16 + '"}'),
    ({"dev": "esp-lcd", "cmd": "print", "row": 0, "col": 15, "value": " ~"},   # hai đầu dải ASCII
     '{"cmd":"print","row":0,"col":15,"value":" ~"}'),
    ({"dev": "esp-lcd", "cmd": "clear"}, '{"cmd":"clear"}'),
])
def test_valid(cmd, payload):
    assert api.esp_payload(api.Command(**cmd)) == payload


BAD = [
    {"cmd": "led"},                                # thiếu tham số
    {"cmd": "led", "value": 1, "x": 1},            # thừa
    {"cmd": "led", "value": 2},                    # ngoài khoảng
    {"cmd": "led", "value": -1},
    {"cmd": "led", "value": "1"},                  # sai kiểu
    {"cmd": "led", "value": True},
    {"cmd": "text", "line": 0, "value": "x"},      # lệnh của esp-lcd, không phải esp-dht
    {"cmd": "reboot"},                             # không có trong commands.yaml
    {"dev": "esp-la", "cmd": "led", "value": 1},   # thiết bị không có trong commands.yaml
    {"dev": "esp-lcd", "cmd": "text", "line": 0, "value": "Nhiệt độ"},
    {"dev": "esp-lcd", "cmd": "text", "line": 0, "value": "a\nb"},
    {"dev": "esp-lcd", "cmd": "text", "line": 0, "value": "x" * 17},
    {"dev": "esp-lcd", "cmd": "clear", "value": 1},
    {"cmd": "led", "value": 1, "dev": "ESP/+"},
    {"cmd": "led", "value": 1, "dev": None},
]


@pytest.mark.parametrize("cmd", BAD)
def test_invalid(sent, cmd):
    body = {"dev": "esp-dht", **cmd}
    with pytest.raises(ValidationError):
        api.Command(**body)
    assert http.post("/cmd", json=body).status_code == 422
    assert sent == []


def test_http(sent):
    ok = {"cmd": "led", "value": 1}
    assert http.post("/cmd", json={"dev": "esp-dht", **ok}).status_code == 200
    assert http.post("/cmd", json={"dev": "esp-adc", **ok}).status_code == 409
    assert http.post("/cmd", json={"dev": "esp-lcd", "cmd": "clear"}).status_code == 409   # chưa từng thấy
    assert sent == [("cmd/esp-dht", '{"cmd":"led","value":1}')]
    assert http.get("/devices").json() == [{"dev": "esp-adc", "status": "offline"},
                                           {"dev": "esp-dht", "status": "online"}]
    api.status["gateway"] = "offline"   # gateway chết → mọi thiết bị coi như offline
    assert http.post("/cmd", json={"dev": "esp-dht", **ok}).status_code == 409


def test_health_has_version():
    assert http.get("/health").json() == {"version": api.APP_VERSION, "mqtt_connected": False}


def test_cloud(sent, capsys):
    def cloud(payload):
        api.on_message(None, None, SimpleNamespace(topic="cloud/cmd", payload=payload))
    cloud(b'{"dev":"esp-dht","cmd":"led","value":0}')
    assert sent == [("cmd/esp-dht", '{"cmd":"led","value":0}')]
    for bad in (b'{"dev":"esp-dht","cmd":"led","value":9}', b"\xff",
                b'{"dev":"esp-dht","cmd":"clear"}',               # lệnh của thiết bị khác
                b'{"dev":"esp-la","cmd":"led","value":1}',        # thiết bị không khai
                b'{"dev":"esp-adc","cmd":"led","value":1}'):      # offline
        cloud(bad)
        assert "TỪ CHỐI" in capsys.readouterr().out
    assert len(sent) == 1


def published_meta(module):
    """Giả lập broker vừa nhận kết nối, trả nội dung meta/commands mà api publish."""
    client = Mock()
    module.on_connect(client, None, None, "Success", None)
    client.publish.assert_called_once()
    (topic, payload), options = client.publish.call_args
    assert topic == "meta/commands"
    assert options == {"qos": 1, "retain": True}
    return json.loads(payload)


def test_meta_commands_matches_yaml():
    raw = yaml.safe_load(Path(api.__file__).with_name("commands.yaml").read_text(encoding="utf-8"))
    assert published_meta(api) == raw
    assert published_meta(api)["esp-lcd"]["clear"] == {}


@pytest.mark.parametrize("text", [
    None,                                              # thiếu file
    "esp-dht: {led: [",                                # sai cú pháp
    "",
    "- led",
    "led: {value: {type: int, min: 0, max: 1}}",       # cấu trúc cũ, không theo thiết bị
    "esp-dht: {led: {value: {type: bool}}}",
    "esp-dht: {led: {value: {type: int, maxx: 1}}}",   # gõ sai tên giới hạn
    "esp-dht: {led: {value: {type: int, max: '1'}}}",
    "2026-01-01: {led: {}}",                           # YAML đọc thành ngày, không đổi ra JSON được
])
def test_bad_commands_yaml_starts_and_rejects_all(tmp_path, capsys, text):
    shutil.copy(api.__file__, tmp_path / "api.py")
    if text is not None:
        (tmp_path / "commands.yaml").write_text(text)
    spec = importlib.util.spec_from_file_location("api_bad", tmp_path / "api.py")
    bad = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bad)   # khởi động như thật
    try:
        assert "từ chối mọi lệnh" in capsys.readouterr().out
        client = TestClient(bad.app)
        assert client.get("/health").status_code == 200
        body = {"dev": "esp-dht", "cmd": "led", "value": 1}
        assert client.post("/cmd", json=body).status_code == 422
        meta = published_meta(bad)
        assert list(meta) == ["error"] and meta["error"]
    finally:
        bad.mqttc.loop_stop()


# ---------- OTA ----------

DEV = "quoc-dht"
FILE = b"\xe9" + bytes(range(256)) * 10       # 2561 byte


def post_ota(content=FILE, **data):
    return http.post("/ota", data={"dev": DEV, **data}, files={"file": ("firmware.bin", content)})


@pytest.fixture
def up(sent, monkeypatch):
    for name in ("uploads", "firmwares"):
        monkeypatch.setattr(api, name, {})
    monkeypatch.setattr(api, "ota_busy", {})
    api.status[DEV] = "online"
    monkeypatch.setattr(api, "ended", api.deque(maxlen=100))
    timers = []

    def timer(seconds, run, args):
        timers.append(SimpleNamespace(seconds=seconds, fire=lambda: run(*args), start=lambda: None, cancel=lambda: None))
        return timers[-1]
    monkeypatch.setattr(api.threading, "Timer", timer)

    def chunks(upload="a" * 32, dev=DEV, content=FILE, step=1000, **change):
        total = -(-len(content) // step)
        return [{"upload": upload, "dev": dev, "seq": i, "total": total, "size": len(content),
                 "sha256": hashlib.sha256(content).hexdigest(),
                 "data": base64.b64encode(content[i * step:(i + 1) * step]).decode(), **change} for i in range(total)]

    def cloud(*packets):
        for c in packets:
            api.on_message(None, None, SimpleNamespace(topic="cloud/cmd", payload=json.dumps(c).encode()))
    acks = lambda: [(d["ota"], d["upload"][0]) for t, p in sent if t == f"ack/{DEV}" for d in [json.loads(p)]]
    detail = lambda: json.loads(sent[-1][1])["detail"]
    jobs = lambda: [json.loads(p) for t, p in sent if t == f"ota/{DEV}"]
    yield SimpleNamespace(chunks=chunks, cloud=cloud, acks=acks, detail=detail, jobs=jobs, timers=timers, sent=sent)
    for folder in [u.dir for u in api.uploads.values()] + [f for _, f in api.firmwares.values()]:
        folder.cleanup()


@pytest.mark.parametrize("order", [[0, 1, 2], [2, 0, 1], [0, 0, 1, 1, 2, 2]])     # đúng, lộn thứ tự, lặp (QoS 1)
def test_upload_joins_and_starts_ota(up, order):
    packets = up.chunks()
    up.cloud(*[packets[i] for i in order[:-1]])
    assert up.acks() == [("uploading", "a")]
    up.cloud(packets[order[-1]], *packets)          # gói đến muộn sau khi xong không mở phiên mới
    sha = hashlib.sha256(FILE).hexdigest()
    assert up.jobs() == [{"url": "http://api:8000/firmware/" + "a" * 32, "sha256": sha, "size": len(FILE),
                          "version": f"upload-{sha[:8]}"}]
    assert up.acks() == [("uploading", "a")] and api.uploads == {}
    assert http.get("/firmware/" + "a" * 32).content == FILE
    assert http.get("/firmware/" + "b" * 32).status_code == 404
    assert post_ota().status_code == 409            # thiết bị đang bận
    folder = Path(api.firmwares[DEV][1].name)
    for ack in (b'{"ota":"flashing"}', b'{"ack":"led","ota":"done"}'):     # ack của ESP không kết thúc được OTA
        api.on_message(None, None, SimpleNamespace(topic=f"ack/{DEV}", payload=ack))
    assert folder.exists() and DEV in api.ota_busy
    api.on_message(None, None, SimpleNamespace(topic=f"ack/{DEV}", payload=b'{"ota":"done"}'))
    assert not folder.exists() and api.firmwares == {} and api.ota_busy == {}


def test_upload_timeout_with_missing_chunk(up):
    packets = up.chunks()
    up.cloud(packets[0], packets[2])
    folder = Path(api.uploads[DEV].dir.name)
    [timer] = up.timers
    assert timer.seconds == 120
    timer.fire()
    assert up.acks()[-1] == ("rejected", "a") and "2/3" in up.detail()
    assert up.jobs() == [] and api.uploads == {} and api.ota_busy == {} and not folder.exists()
    up.cloud(packets[1])                            # gói thiếu đến sau khi đã hủy
    assert len(up.acks()) == 2 and api.uploads == {}
    up.cloud(*up.chunks("b" * 32))                  # phiên mới chạy được ngay
    assert len(up.jobs()) == 1
    timer.fire()                                    # hẹn giờ cũ không đụng phiên khác
    assert up.acks()[-1] == ("uploading", "b")


@pytest.mark.parametrize("change,detail", [
    ({"sha256": "0" * 64}, "sha256"), ({"size": len(FILE) + 1}, "không đủ"), ({"size": 1500}, "nhiều hơn"),
    ({"size": 2 * 1024 * 1024 + 1}, "tối đa"), ({"data": "%%%"}, ""),
])
def test_upload_bad_file(up, change, detail):
    up.cloud(*up.chunks(**change))
    assert [a for a in up.acks() if a[0] == "rejected"] == [("rejected", "a")] and detail in up.detail()
    assert up.jobs() == [] and api.uploads == {} and api.ota_busy == {}


def test_upload_changed_header_midway(up):
    first, second, _ = up.chunks()
    up.cloud(first, {**second, "total": 4})
    assert up.acks()[-1] == ("rejected", "a") and up.jobs() == []


def test_two_uploads_same_device(up):
    first, second = up.chunks("a" * 32), up.chunks("b" * 32)
    up.cloud(first[0], *second, *first[1:])
    assert up.acks() == [("uploading", "a"), ("rejected", "b")]     # báo từ chối đúng một lần
    assert len(up.jobs()) == 1 and up.jobs()[0]["url"].endswith("a" * 32)
    up.cloud(*up.chunks("c" * 32))                  # đang nạp
    assert up.acks()[-1] == ("rejected", "c") and len(up.jobs()) == 1
    api.on_message(None, None, SimpleNamespace(topic=f"ack/{DEV}", payload=json.dumps(
        {"ota": "rejected", "upload": "c" * 32}).encode()))
    assert DEV in api.ota_busy                      # "rejected" không mở khóa lần đang chạy


def test_upload_for_device_not_here_is_silent(up, capsys):
    up.cloud(*up.chunks(dev="esp-khac"))            # thiết bị của máy Edge khác
    api.status[DEV] = "offline"
    up.cloud(*up.chunks("b" * 32))
    assert up.sent == [] and api.uploads == {}


@pytest.mark.parametrize("change", [
    {"upload": "../x"}, {"dev": "../x"}, {"total": 257}, {"total": 0}, {"seq": -1}, {"size": 0}, {"url": "x"}, {"sha256": "x"},
])
def test_upload_bad_packet_is_dropped(up, capsys, change):
    up.cloud(up.chunks(**change)[0])
    out = capsys.readouterr().out
    assert "TỪ CHỐI gói file" in out and len(out) < 300 and up.sent == []


def test_upload_broker_down(up, monkeypatch):
    monkeypatch.setattr(api.mqttc, "publish", lambda topic, payload: SimpleNamespace(rc=4))
    up.cloud(*up.chunks())
    assert api.firmwares == {} and api.uploads == {} and api.ota_busy == {}


def test_http_ota(up):
    r = post_ota()
    sha = hashlib.sha256(FILE).hexdigest()
    [job] = up.jobs()
    assert r.status_code == 202 and r.json() == {"dev": DEV, **job}
    assert (job["sha256"], job["size"], job["version"]) == (sha, len(FILE), f"upload-{sha[:8]}")
    assert http.get(job["url"].removeprefix(api.API_URL)).content == FILE
    assert post_ota().status_code == 409            # đang nạp
    up.cloud(*up.chunks())
    assert up.acks() == [("rejected", "a")] and len(up.jobs()) == 1


@pytest.mark.parametrize("content,data,code", [
    (b"hello", {}, 422), (b"", {}, 422), (FILE, {"dev": "../x"}, 422),
    (b"\xe9" * (2 * 1024 * 1024 + 1), {}, 413), (FILE, {"dev": "esp-adc"}, 409), (FILE, {"dev": "chua-thay"}, 409),
])
def test_http_ota_rejected(up, content, data, code):
    assert post_ota(content, **data).status_code == code
    assert up.sent == [] and api.firmwares == {} and api.ota_busy == {}


def test_http_ota_old_json_and_broker_down(up, monkeypatch):
    assert http.post("/ota", json={"dev": DEV, "version": "1.1"}).status_code == 422
    monkeypatch.setattr(api.mqttc, "publish", lambda topic, payload: SimpleNamespace(rc=4))
    assert post_ota().status_code == 503
    assert api.firmwares == {} and api.ota_busy == {}


def test_old_version_command_is_rejected_with_ack(up):
    api.ota_busy[DEV] = api.time.monotonic()        # kể cả khi đang nạp, và không làm mất khóa
    up.cloud({"dev": DEV, "ota": "1.1"}, {"dev": DEV, "ota": 1.1, "x": 1})
    assert [t for t, _ in up.sent] == [f"ack/{DEV}"] * 2
    ack = json.loads(up.sent[0][1])
    assert ack["ota"] == "rejected" and "phiên bản" in ack["detail"]
    api.on_message(None, None, SimpleNamespace(topic=f"ack/{DEV}", payload=up.sent[0][1].encode()))
    assert DEV in api.ota_busy
    up.cloud({"dev": "a/b", "ota": "1.1"}, {"ota": "1.1"}, {"dev": ["x"], "ota": "1.1"})   # không có topic hợp lệ để trả
    assert len(up.sent) == 2

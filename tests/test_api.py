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

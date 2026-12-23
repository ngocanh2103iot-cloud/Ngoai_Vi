from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import api

http = TestClient(api.app)


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(api, "status", {"gateway": "online", "esp-dht": "online", "esp-imu": "offline"})
    monkeypatch.setattr(api.mqttc, "publish",
                        lambda topic, payload: out.append((topic, payload)) or SimpleNamespace(rc=0))
    return out


@pytest.mark.parametrize("cmd,payload", [
    ({"cmd": "led", "value": 1}, '{"cmd":"led","value":1}'),
    ({"cmd": "text", "line": 7, "value": "x" * 21}, '{"cmd":"text","line":7,"value":"' + "x" * 21 + '"}'),
    ({"cmd": "clear"}, '{"cmd":"clear"}'),
])
def test_valid(cmd, payload):
    assert api.esp_payload(api.Command(dev="esp-dht", **cmd)) == payload


BAD = [
    {"cmd": "led"},                                # thiếu tham số
    {"cmd": "led", "value": 1, "x": 1},            # thừa
    {"cmd": "led", "value": 2},                    # ngoài khoảng
    {"cmd": "led", "value": -1},
    {"cmd": "led", "value": "1"},                  # sai kiểu
    {"cmd": "led", "value": True},
    {"cmd": "text", "line": 0, "value": "x" * 22},
    {"cmd": "clear", "value": 1},
    {"cmd": "reboot"},                             # không có trong commands.yaml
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
    assert http.post("/cmd", json={"dev": "esp-imu", **ok}).status_code == 409
    assert http.post("/cmd", json={"dev": "esp-la", **ok}).status_code == 409
    assert sent == [("cmd/esp-dht", '{"cmd":"led","value":1}')]
    assert http.get("/devices").json() == [{"dev": "esp-dht", "status": "online"},
                                           {"dev": "esp-imu", "status": "offline"}]
    api.status["gateway"] = "offline"   # gateway chết → mọi thiết bị coi như offline
    assert http.post("/cmd", json={"dev": "esp-dht", **ok}).status_code == 409


def test_cloud(sent, capsys):
    def cloud(payload):
        api.on_message(None, None, SimpleNamespace(topic="cloud/cmd", payload=payload))
    cloud(b'{"dev":"esp-dht","cmd":"led","value":0}')
    assert sent == [("cmd/esp-dht", '{"cmd":"led","value":0}')]
    for bad in (b'{"dev":"esp-dht","cmd":"led","value":9}', b"\xff", b'{"dev":"esp-imu","cmd":"clear"}'):
        cloud(bad)
        assert "TỪ CHỐI" in capsys.readouterr().out
    assert len(sent) == 1


@pytest.mark.parametrize("text", ["led: {value: {type: bool}}", "t: {v: {type: str, maxlen: 3}}"])
def test_bad_commands_yaml(text):
    with pytest.raises(ValueError):
        api.load_commands(text)

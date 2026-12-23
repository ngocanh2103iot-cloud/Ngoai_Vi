import json

import pytest

import reader


@pytest.fixture
def published(monkeypatch):
    out = []
    monkeypatch.setattr(reader, "devs", {})
    monkeypatch.setattr(reader.mqttc, "publish",
                        lambda topic, payload, retain=False: out.append((topic, payload, retain)))
    return out


@pytest.mark.parametrize("line,kind", [
    ('{"dev":"esp-dht","seq":42,"temp":27.0}', "data"),
    ('{"seq":1}', "data"),
    ('{"dev":"esp-oled","ack":"text"}', "ack"),
    ("rst:0x1 (POWERON_RESET)", "text"),
    ("42", "text"),
    ('{"dev":"esp-dht","temp":NaN}', "text"),
    ("\ufffd\ufffdx", "garbage"),
])
def test_parse_line(line, kind):
    got, data = reader.parse_line(line)
    assert got == kind
    assert (data is not None) == (kind in ("data", "ack"))


def test_data_and_ack_topics(published):
    link = reader.Link("/dev/ttyUSB0")
    assert link.handle_line('{"dev":"esp-dht","seq":1}')
    assert link.handle_line('{"ack":"led"}')   # firmware cũ: ack thiếu dev vẫn giữ tên cổng
    assert published[0] == ("status/esp-dht", "online", True)
    topic, payload, retain = published[1]
    data = json.loads(payload)
    assert (topic, retain, data["seq"], data["port"]) == ("sensor/esp-dht", False, 1, "ttyUSB0")
    assert "ts" in data
    assert [p[0] for p in published[2:]] == ["ack/esp-dht"]


def test_garbage_and_boot_log(published):
    link = reader.Link("/dev/ttyUSB0")
    assert link.handle_line("ets Jun  8 2016")
    assert not link.handle_line("\ufffd")
    assert published == []


@pytest.mark.parametrize("dev", [None, 5, "", "ESP", "a/b", "+", "gateway", "x" * 33, "a\n"])
def test_missing_or_invalid_dev(published, dev):
    link = reader.Link("/dev/pts/3")
    reader.identify(link, {"dev": dev})
    assert link.dev == "unknown-pts-3"


def test_dev_change_and_duplicate(published):
    a, b = reader.Link("/dev/ttyUSB0"), reader.Link("/dev/ttyUSB1")
    reader.identify(a, {"dev": "esp-a"})
    reader.identify(b, {"dev": "esp-a"})
    assert b.dev == "esp-a-dup-ttyUSB1"
    reader.identify(a, {"dev": "esp-new"})
    assert ("status/esp-a", "offline", True) in published
    reader.identify(b, {"dev": "esp-a"})   # tên đã được nhả
    assert reader.devs == {"esp-new": a, "esp-a": b}
    reader.release(b)
    assert published[-1] == ("status/esp-a", "offline", True)

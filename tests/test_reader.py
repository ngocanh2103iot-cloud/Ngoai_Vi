import errno
import fcntl
import json
import os
import time
from types import SimpleNamespace

import pytest
import serial

import reader


@pytest.fixture
def published(monkeypatch):
    out = []
    monkeypatch.setattr(reader, "devs", {})
    monkeypatch.setattr(reader.mqttc, "publish",
                        lambda topic, payload, qos=0, retain=False: out.append((topic, payload, retain)))
    return out


@pytest.mark.parametrize("line,kind", [
    ('{"dev":"esp-dht","seq":42,"temp":27.0}', "data"),
    ('{"seq":1}', "data"),
    ('{"dev":"esp-oled","ack":"text"}', "ack"),
    ('{"dev":"esp-lcd","hb":1}', "hb"),
    ("rst:0x1 (POWERON_RESET)", "text"),
    ("42", "text"),
    ('{"dev":"esp-dht","temp":NaN}', "text"),
    ("\ufffd\ufffdx", "garbage"),
])
def test_parse_line(line, kind):
    got, data = reader.parse_line(line)
    assert got == kind
    assert (data is not None) == (kind in ("data", "ack", "hb"))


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


def wait_for(cond):
    deadline = time.monotonic() + 3
    while not cond() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert cond()


@pytest.fixture
def ports(published, monkeypatch):
    """Cổng giả {đường dẫn: gid}; session thật được thay bằng "định danh rồi chờ đóng"."""
    gids, links, skipped = {}, {}, {}
    real_stat = os.stat
    monkeypatch.setattr(reader.os, "stat", lambda p, *a, **k: SimpleNamespace(st_gid=gids[p])
                        if p in gids else real_stat(p, *a, **k))
    monkeypatch.setattr(reader.glob, "glob", lambda pattern: list(gids))
    monkeypatch.setattr(reader, "PORT_GLOBS", ["*"])
    monkeypatch.setattr(reader, "EXTRA_PORTS", [])
    monkeypatch.setattr(reader, "ESP_GID", 2000)
    monkeypatch.setattr(reader, "REQUIRE_ESP_GROUP", True)

    def session(link):
        reader.identify(link, {"dev": f"esp-{link.name[-1]}"})
        link.stop.wait()
    monkeypatch.setattr(reader.Link, "session", session)
    yield SimpleNamespace(gids=gids, links=links, scan=lambda: reader.scan(links, skipped))
    for link in links.values():
        link.close()
        link.join(3)


U0, U1 = "/dev/ttyUSB0", "/dev/ttyUSB1"


def test_esp_group_opened_other_skipped_once(ports, capsys):
    ports.gids.update({U0: 2000, U1: 987654})
    for _ in range(3):
        ports.scan()
    assert list(ports.links) == [U0]
    wait_for(lambda: "esp-0" in reader.devs)
    skip = "[ttyUSB1] bỏ qua: cổng thuộc nhóm {}, không phải esp"
    out = capsys.readouterr().out
    assert out.count("bỏ qua") == 1 and skip.format(987654) in out
    ports.gids[U1] = 0   # trạng thái đổi → log lại một lần, có tên nhóm
    ports.scan()
    ports.scan()
    out = capsys.readouterr().out
    assert out.count("bỏ qua") == 1 and skip.format("root") in out


def test_revoke_and_restore(ports, published, capsys):
    ports.gids.update({U0: 2000, U1: 2000})
    ports.scan()
    wait_for(lambda: reader.devs.keys() == {"esp-0", "esp-1"})
    kept, revoked = ports.links[U0], ports.links[U1]
    ports.gids[U1] = 20
    ports.scan()
    revoked.join(3)
    assert not revoked.is_alive() and kept.is_alive()
    assert published[-1] == ("status/esp-1", "offline", True)
    assert reader.devs == {"esp-0": kept}
    ports.scan()
    out = capsys.readouterr().out
    assert out.count("[ttyUSB1|esp-1] quyền bị thu hồi (không còn thuộc nhóm esp) → đóng cổng") == 1
    ports.gids[U1] = 2000
    ports.scan()
    wait_for(lambda: published[-1] == ("status/esp-1", "online", True))
    assert ports.links[U0] is kept


def test_group_check_disabled(ports, monkeypatch):
    monkeypatch.setattr(reader, "REQUIRE_ESP_GROUP", False)
    ports.gids.update({U0: 20, U1: 5})
    ports.scan()
    assert ports.links.keys() == {U0, U1}


def test_permission_error_logged_once(published, monkeypatch, capsys):
    link = reader.Link(U0)
    tries = []

    def denied(*args, **kwargs):
        tries.append(1)
        if len(tries) == 3:
            link.stop.set()
        raise serial.SerialException(errno.EACCES, "could not open port")
    monkeypatch.setattr(reader.serial, "Serial", denied)
    monkeypatch.setattr(link.stop, "wait", lambda timeout=None: None)
    link.run()
    assert len(tries) == 3
    assert capsys.readouterr().out.count("không đủ quyền") == 1


def test_heartbeat_only_sets_online(published, capsys):
    link = reader.Link(U0)
    for _ in range(3):
        assert link.handle_line('{"dev":"esp-lcd","hb":1}')
    assert published == [("status/esp-lcd", "online", True)]   # không có sensor/ hay topic khác
    assert capsys.readouterr().out.count("heartbeat") == 1


@pytest.mark.parametrize("line", ['{"dev":"esp-lcd","hb":1}', '{"dev":"esp-lcd","t":1}'])
def test_offline_timeout_and_back(published, line):
    def statuses():
        return [p[1] for p in published if p == ("status/esp-lcd", p[1], True)]
    link = reader.Link(U0)
    link.handle_line(line)
    link.check_timeout()
    assert statuses() == ["online"]
    link.last_valid -= reader.OFFLINE_TIMEOUT + 1
    link.handle_line("ets Jun  8 2016")   # log khởi động không phải dòng hợp lệ
    link.check_timeout()
    link.check_timeout()
    assert statuses() == ["online", "offline"]
    assert reader.devs == {"esp-lcd": link}   # vẫn giữ tên và cổng
    link.handle_line(line)
    assert statuses() == ["online", "offline", "online"]


def test_reconnect_republishes_real_status(published, monkeypatch):
    monkeypatch.setattr(reader.mqttc, "subscribe", lambda topics: None)
    a, b = reader.Link(U0), reader.Link(U1)
    a.handle_line('{"dev":"esp-a","hb":1}')
    b.handle_line('{"dev":"esp-b","hb":1}')
    reader.set_online(b, False)
    published.clear()
    reader.on_connect(reader.mqttc, None, None, 0, None)
    assert published == [("status/gateway", "online", True), ("status/esp-a", "online", True),
                         ("status/esp-b", "offline", True)]


def test_status_refreshed_periodically(published, monkeypatch):
    a, b = reader.Link(U0), reader.Link(U1)
    a.handle_line('{"dev":"esp-a","hb":1}')
    b.handle_line('{"dev":"esp-b","hb":1}')
    reader.set_online(b, False)
    published.clear()
    clock, sent_at = [1000.0], []

    def sleep(seconds):
        sent_at.extend(clock[0] - 1000 for p in published if p[0] == "status/gateway")
        assert all(p in [("status/gateway", "online", True), ("status/esp-a", "online", True)]
                   for p in published)   # không có esp-b (offline), không có sensor/
        assert len(published) in (0, 2)
        published.clear()
        clock[0] += seconds
        if clock[0] > 1065:
            raise KeyboardInterrupt
    monkeypatch.setattr(reader, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    monkeypatch.setattr(reader, "scan", lambda links, skipped: None)
    monkeypatch.setattr(reader.signal, "signal", lambda *args: None)
    monkeypatch.setattr(reader, "MQTT_HOST", "")
    assert reader.STATUS_REFRESH_S == 20
    with pytest.raises(KeyboardInterrupt):
        reader.main()
    assert sent_at == [20, 40, 60]
    assert published == [("status/gateway", "offline", True)]   # chỉ còn tin báo tắt


# ---------- OTA: nhả cổng cho flasher ----------

@pytest.fixture
def ota(ports, published, monkeypatch):
    """Hai cổng đang chạy; ota.send() giả lập tin MQTT rồi chạy một nhịp của vòng chính."""
    monkeypatch.setattr(reader, "held", {})
    monkeypatch.setattr(reader, "returned", {})
    ports.gids.update({U0: 2000, U1: 2000})
    ports.scan()
    wait_for(lambda: reader.devs.keys() == {"esp-0", "esp-1"})

    def tick():
        reader.handle_ota(ports.links)
        ports.scan()

    def send(topic, **data):
        reader.on_message(None, None, SimpleNamespace(topic=topic, payload=json.dumps(data).encode(), retain=False))
        tick()
    ports.tick, ports.send = tick, send
    ports.acks = lambda: [json.loads(p[1]) for p in published if p[0].startswith("ack/")]
    return ports


@pytest.mark.parametrize("result", ["done", "failed"])
def test_ota_release_and_take_back(ota, published, result):
    kept, given = ota.links[U0], ota.links[U1]
    ota.send("ota/esp-1", version="1.1")
    assert not given.is_alive()
    # cổng đóng và báo offline xong mới báo cho flasher
    assert published[-2] == ("status/esp-1", "offline", True)
    topic, payload, retain = published[-1]
    assert (topic, json.loads(payload), retain) == ("ota/esp-1/released", {"port": U1, "hold_s": 300}, False)
    for _ in range(3):
        ota.tick()
    ota.send("ota/esp-1", version="1.1")           # yêu cầu lặp: không nhả lần hai
    ota.send("ota/esp-0/done")                     # của thiết bị khác
    assert list(ota.links) == [U0] and ota.links[U0] is kept and kept.is_alive()
    assert [p[0] for p in published].count("ota/esp-1/released") == 1
    ota.send(f"ota/esp-1/{result}")
    wait_for(lambda: published[-1] == ("status/esp-1", "online", True))
    assert reader.returned == {U1: "esp-1"}         # dòng hợp lệ đầu tiên của cổng này sẽ được báo cho flasher
    assert ota.links[U0] is kept and kept.is_alive()
    assert ("status/esp-0", "offline", True) not in published
    assert ota.acks() == []


def test_ota_hold_timeout(ota, monkeypatch):
    ota.send("ota/esp-1", version="1.1")
    monkeypatch.setattr(reader, "held", {U1: ("esp-1", "1.1", time.monotonic() - 1)})
    ota.tick()
    assert reader.held == {} and U1 in ota.links
    [ack] = ota.acks()
    assert (ack["ota"], ack["version"]) == ("failed", "1.1") and "300s" in ack["detail"]


def test_ota_unknown_device_and_bad_payload(ota):
    for data in ({}, {"version": "1.1"}, {"version": "1.1", "port": U0}, {"version": "1.1", "port": [U0]}):
        ota.send("ota/esp-x", **data)              # U0 đang là esp-0: không được lấy cổng của thiết bị khác
    assert ota.links.keys() == {U0, U1} and reader.held == {}
    assert [a["ota"] for a in ota.acks()] == ["failed"] * 3


def test_ota_rollback_by_port(ota, published):
    reader.release(ota.links[U1])                  # firmware mới không gửi gì: cổng mở nhưng chưa có tên
    ota.send("ota/esp-1", version="1.1", port=U1, rollback=True)
    assert published[-1][0] == "ota/esp-1/released"
    assert reader.held.keys() == {U1}


@pytest.mark.parametrize("line,name", [
    ('{"dev":"esp-new","temp":1}', "esp-new"), ('{"dev":"esp-new","hb":1}', "esp-new"),
    ('{"temp":1}', "unknown-ttyUSB1"),
])
def test_first_valid_line_after_flashing_is_reported_once(published, monkeypatch, line, name):
    monkeypatch.setattr(reader, "returned", {U1: "esp-old"})
    link, other = reader.Link(U1), reader.Link(U0)
    other.handle_line('{"dev":"esp-0","hb":1}')    # cổng khác
    link.handle_line("ets Jul 29 2019 12:21:46")   # log khởi động không tính
    alive = lambda: [json.loads(p[1]) for p in published if p[0] == "ota/esp-old/alive"]
    assert alive() == []
    link.handle_line(line)
    link.handle_line(line)
    assert alive() == [{"port": U1, "dev": name}]
    assert not any(p[0] == "status/esp-old" for p in published)     # tên cũ giữ nguyên offline từ lúc nhả cổng


def test_held_port_is_never_opened(ports, published, monkeypatch):
    """Trong lúc nhả, vòng quét chỉ liệt kê và stat; không mở bằng pyserial hay os.open."""
    ports.gids.update({U0: 2000, U1: 2000})
    monkeypatch.setattr(reader, "held", {U1: ("esp-1", "x", time.monotonic() + 300)})
    opened = []
    monkeypatch.setattr(reader.Link, "session", lambda link: (reader.serial.Serial(link.path), link.stop.wait()))
    monkeypatch.setattr(reader.serial, "Serial", opened.append)
    real_open = os.open
    monkeypatch.setattr(os, "open", lambda path, *a, **k: (opened.append(path), real_open(path, *a, **k))[1])
    for _ in range(5):
        reader.handle_ota(ports.links)
        ports.scan()
    wait_for(lambda: U0 in opened)
    assert U1 not in opened and U1 not in ports.links


def test_port_locked_by_esptool_is_not_used(published):
    """Reader khởi động lại giữa lúc nạp thì quên cổng đang nhả: khóa của esptool phải chặn nó."""
    master, slave = os.openpty()
    try:
        fcntl.flock(slave, fcntl.LOCK_EX | fcntl.LOCK_NB)      # như esptool: pyserial exclusive=True
        link = reader.Link(os.ttyname(slave))
        with pytest.raises(reader.serial.SerialException, match="exclusively lock"):
            link.session()
        assert link.ser is None
    finally:
        os.close(master)
        os.close(slave)

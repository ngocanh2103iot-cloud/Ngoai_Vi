import csv
from types import SimpleNamespace

import logger


def test_writes_data_and_skips_heartbeat(tmp_path, monkeypatch):
    path = tmp_path / "sensor.csv"
    monkeypatch.setattr(logger, "CSV_PATH", str(path))

    def receive(payload):
        logger.on_message(None, None, SimpleNamespace(topic="sensor/esp-lcd", payload=payload))
    receive(b'{"dev":"esp-lcd","hb":1}')
    assert not path.exists()
    receive(b'{"dev":"esp-lcd","temp":27.0}')
    receive(b'{"dev":"esp-lcd","hb":1,"temp":1}')
    receive(b"not json")
    rows = list(csv.reader(path.open()))
    assert rows[0] == ["time", "dev", "data"]
    assert [r[1:] for r in rows[1:]] == [["esp-lcd", '{"temp":27.0}']]

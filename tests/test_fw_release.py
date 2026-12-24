import pytest

import api
import fw_release


def test_parse_tag():
    assert fw_release.parse_tag("fw-dht-v1.1") == ("dht", "1.1")
    assert fw_release.parse_tag("fw-a-v2-v1.0-rc1") == ("a-v2", "1.0-rc1")
    for bad in ("fw-dht-1.1", "v1.1", "fw-dht-v", "fw-DHT-v1", "fw-dht-v1/../x"):
        with pytest.raises(SystemExit):
            fw_release.parse_tag(bad)


def test_projects_match_ota_yaml():
    projects = fw_release.find_projects()
    assert {dev: name for name, (_, _, dev, _) in projects.items()} == api.OTA_PROJECTS
    for folder, _, dev, _ in projects.values():
        assert f'\\"dev\\":\\"{dev}\\"' in (folder / "src/main.cpp").read_text(encoding="utf-8")


def test_offset():
    assert fw_release.app_offset({"application_offset": "0x10000"}, "esp32") == "0x10000"
    assert fw_release.app_offset({}, "esp8266") == "0x0"
    with pytest.raises(SystemExit):
        fw_release.app_offset({}, "esp32")

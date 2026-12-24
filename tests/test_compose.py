from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent


def test_portainer_server_and_agent_same_pinned_version():
    def tag(path, service):
        services = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["services"]
        return services[service]["image"].split(":", 1)[1]
    agent = tag("docker-compose.yml", "portainer-agent")
    assert agent == tag("portainer/docker-compose.yml", "portainer")
    assert "latest" not in agent


def test_flasher_has_same_device_access_as_reader():
    services = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
    reader, flasher = services["reader"], services["flasher"]
    for key in ("device_cgroup_rules", "group_add", "volumes"):
        assert flasher[key] == reader[key]
    for service in (reader, flasher):
        assert "privileged" not in service and "docker.sock" not in str(service)

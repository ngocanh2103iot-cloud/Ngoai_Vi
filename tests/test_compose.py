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

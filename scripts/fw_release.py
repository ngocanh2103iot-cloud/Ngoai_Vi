"""Build firmware từ tag fw-<project>-v<version> và tạo manifest.json cho OTA (docs/ota.md).

Dùng: python scripts/fw_release.py fw-dht-v1.1 dist
Project là file platformio.ini có custom_ota_project trùng tên. Chip và offset lấy từ PlatformIO.
"""
import configparser
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# version: cùng quy tắc với api/api.py
TAG_RE = re.compile(r"fw-([a-z0-9-]+)-v([0-9][0-9A-Za-z.-]{0,31})")


def parse_tag(tag):
    m = TAG_RE.fullmatch(tag)
    if not m:
        sys.exit(f"Tag {tag!r} sai dạng fw-<project>-v<version>")
    return m.groups()


def find_projects(root=ROOT):
    """{project: (thư mục, env, dev, board)} từ mọi platformio.ini trong repo."""
    found = {}
    for ini in root.glob("[Ff]irmware/**/platformio.ini"):
        if ".pio" in ini.parts:
            continue
        conf = configparser.ConfigParser(interpolation=None)
        conf.read(ini, encoding="utf-8")
        for section in conf.sections():
            name = conf[section].get("custom_ota_project")
            if name:
                if name in found:
                    sys.exit(f"custom_ota_project {name} bị khai hai lần")
                found[name] = (ini.parent, section.removeprefix("env:"),
                               conf[section]["custom_ota_dev"], conf[section]["board"])
    return found


def app_offset(extra, chip):
    """Địa chỉ phần ứng dụng theo metadata của PlatformIO."""
    if "application_offset" in extra:
        return extra["application_offset"]
    if chip == "esp8266":
        return "0x0"   # platform-espressif8266/builder/main.py: UPLOADCMD = ... $UPLOADERFLAGS 0x0 $SOURCE
    sys.exit(f"PlatformIO không cho biết application_offset của {chip}")


def pio(*args, **kwargs):
    return subprocess.run(["pio", *args], check=True, text=True, **kwargs)


def main(tag, out):
    project, version = parse_tag(tag)
    projects = find_projects()
    if project not in projects:
        sys.exit(f"Không có platformio.ini nào khai custom_ota_project = {project}, chỉ có: {sorted(projects)}")
    folder, env, dev, board = projects[project]
    os.environ["PLATFORMIO_BUILD_FLAGS"] = f'-DFW_VERSION=\\"{version}\\"'
    pio("run", "-d", str(folder), "-e", env)

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    pio("project", "metadata", "-d", str(folder), "-e", env,
        "--json-output", "--json-output-path", str(out / "metadata.json"))
    extra = json.loads((out / "metadata.json").read_text())[env].get("extra", {})
    (out / "metadata.json").unlink()
    boards = json.loads(pio("boards", board, "--json-output", stdout=subprocess.PIPE).stdout)
    chip = next(b["mcu"] for b in boards if b["id"] == board).lower()

    binary = (folder / ".pio/build" / env / "firmware.bin").read_bytes()
    name = f"{tag}.bin"
    (out / name).write_bytes(binary)
    manifest = {"dev": dev, "version": version, "chip": chip, "offset": app_offset(extra, chip),
                "sha256": hashlib.sha256(binary).hexdigest(), "size": len(binary), "file": name}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])

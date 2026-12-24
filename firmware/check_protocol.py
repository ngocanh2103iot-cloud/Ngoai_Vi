"""Check Serial.printf JSON templates without building or running firmware."""

import json
from pathlib import Path
import re


source = (Path(__file__).parent / "src/main.cpp").read_text()
templates = [
    json.loads(literal).replace("%lu", "%d")
    for literal in re.findall(r'Serial\.printf\(("(?:\\.|[^"\\])*")', source)
]
assert len(templates) == 2, "Expected data and read_fail output templates"
assert sum('"err"' in template for template in templates) == 1

for template in templates:
    assert '"dev":"quoc-dht"' in template, "Unexpected device name"
    is_error = '"err"' in template
    for seq in (0, 4294967295):
        for temp, hum in ((0.0, 0.0), (27.0, 65.0), (50.0, 100.0)):
            args = (seq, "1.1") if is_error else (seq, temp, hum, "1.1")
            line = template % args
            assert line.endswith("\n") and line.count("\n") == 1
            assert len(line.encode("utf-8")) <= 512
            payload = json.loads(line)
            expected = {"dev": "quoc-dht", "seq": seq, "fw": "1.1"}
            if is_error:
                expected["err"] = "read_fail"
            else:
                expected.update(temp=temp, hum=hum)
            assert payload == expected, (payload, expected)
            assert re.fullmatch(r"[a-z0-9-]{1,32}", payload["dev"])

print("PASS: data/error JSON, device name, sequence, newline and length")

import json
import sys
from pathlib import Path

det, ocr, destination = sys.argv[1:]
read = lambda path: json.loads(Path(path).read_text())["images"]
lines = read(ocr)
result = {}
for row in read(det):
    name = row["image"]
    assert row["sha256"] == lines[name]["sha256"]
    result[name] = dict(sha256=row["sha256"], observations=dict(
        detector=row["boxes"], printed_text=lines[name]["lines"]))
assert len(result) == len(lines) == 8
with open(destination, "x") as f:
    json.dump(result, f, sort_keys=True, indent=2)

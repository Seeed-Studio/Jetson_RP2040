"""Run from delivery root to compare second-run inputs with both recorded digests."""

from pathlib import Path
import json, hashlib

log = Path("logs/repeat-transfer.log").read_text().splitlines()
checks = 0
for line in log:
    if " {" not in line:
        continue
    name, record = line.split(" ", 1)
    result = json.loads(record)
    if name == "recovery":
        data = b"abc"
    elif name == "Jetson_RP2040.bin":
        data = Path("firmware/Jetson_RP2040_v1.6.bin").read_bytes()
    else:
        if not name.startswith("random-inputs/") or not Path(name).stem.isdigit():
            raise ValueError(name)
        data = (Path("logs/random-inputs") / Path(name).name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if not (
        len(data) == result["size"] and digest == result["host"] == result["rp2040"]
    ):
        raise ValueError(name)
    checks += 1
    print("PASS", name, digest)
if checks != 15 or not log[-1].endswith("error delta 13"):
    raise ValueError("Incomplete test")

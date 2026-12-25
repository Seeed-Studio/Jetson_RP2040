"""Verify the individual samples independently of the live loop."""

import json, sys
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


lines = Path(sys.argv[1]).read_text().splitlines()
base = bytes.fromhex(lines[0].split()[-1])
require(len(base) == 64 and base[:3] == b"JR\x01", "identity")
summary = json.loads(lines[-1])
require(
    summary["count"] == len(lines) - 2 >= 10000 and summary["elapsed"] >= 1800,
    "duration/count",
)
require(
    not any(summary[k] for k in ("timeouts", "failures", "retries")), "failure summary"
)
prev = gap = 0
boot = int.from_bytes(base[8:12], "little")
last = boot
for i, line in enumerate(lines[1:-1], 1):
    index, wall, t, v, s, err = json.loads(line)
    snap = bytes.fromhex(s)
    require(
        i == index and t > prev and err is None and bytes.fromhex(v) == base[3:4], i
    )
    require(len(snap) == 64 and snap[:8] == base[:8] and snap[12:] == base[12:], i)
    require(snap[5] & 2 and snap[14] & 2, i)
    uptime = int.from_bytes(snap[8:12], "little")
    require(uptime >= last and abs(uptime - boot - t) < 2, i)
    gap = max(gap, t - prev)
    prev, last = t, uptime
require(summary["elapsed"] - prev < 1, "last sample")
print(
    "PASS",
    summary,
    "first/last uptime",
    boot,
    last,
    "max sample gap",
    gap,
    "s",
    "error counter",
    int.from_bytes(base[12:14], "little"),
)

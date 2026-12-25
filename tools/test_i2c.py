#!/usr/bin/env python3
import argparse, json, time, sys
from rp2040_ctl import Device

p = argparse.ArgumentParser()
p.add_argument("--bus", type=int, default=0)
p.add_argument("--seconds", type=int, default=1800)
p.add_argument("--count", type=int, default=10000)
a = p.parse_args()
d = Device(a.bus)
start = time.monotonic()
i = fail = timeout = 0
last = 0
base = d.status()
print("initial", time.time(), base.hex(), flush=True)
while i < a.count or time.monotonic() - start < a.seconds:
    v = s = b""
    try:
        v = d.read(3, 1)
        if v != d.identity[3:]:
            raise ValueError("version")
        s = d.status()
        uptime = int.from_bytes(s[8:12], "little")
        if (
            uptime < last
            or not s[5] & 2
            or not s[14] & 2
            or s[:8] != base[:8]
            or s[12:] != base[12:]
        ):
            raise ValueError("status")
        last = uptime
        err = None
    except Exception as e:
        fail += 1
        timeout += isinstance(e, TimeoutError)
        err = repr(e)
    i += 1
    print(
        json.dumps([i, time.time(), time.monotonic() - start, v.hex(), s.hex(), err]),
        flush=True,
    )
    if i >= a.count:
        time.sleep(0.1)
print(
    json.dumps(
        dict(
            count=i,
            elapsed=time.monotonic() - start,
            failures=fail,
            timeouts=timeout,
            retries=0,
        )
    ),
    flush=True,
)
sys.exit(bool(fail))

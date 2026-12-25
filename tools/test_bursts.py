#!/usr/bin/env python3
"""Back-to-back reads of one register, then back-to-back full snapshots."""

import time
from rp2040_ctl import Device

device = Device()
base = device.status()
last = int.from_bytes(base[8:12], "little")
print("base", base.hex())
for reg, size in ((3, 1), (0, 64)):
    start = time.monotonic()
    for i in range(10000):
        value = device.read(reg, size)
        print(reg, i, time.monotonic() - start, value.hex())
        if reg:
            if value != base[3:4]:
                raise ValueError("version mismatch")
        else:
            uptime = int.from_bytes(value[8:12], "little")
            if (
                value[:8] != base[:8]
                or value[12:] != base[12:]
                or uptime < last
                or not value[5] & value[14] & 2
            ):
                raise ValueError("status mismatch")
            last = uptime
    print("PASS", reg, size, 10000, time.monotonic() - start)

#!/usr/bin/env python3
"""Run separately from the status soak. Saves every random input."""

import argparse, os, time, sys, subprocess, json, hashlib, struct
from pathlib import Path
from rp2040_ctl import Device, packet, crc


def check(ok, case):
    print("PASS" if ok else "FAIL", case, flush=True)
    if not ok:
        raise ValueError(case)


def errors():
    return int.from_bytes(d.status()[12:14], "little")


def report(label, data):
    print(label, json.dumps(d.transfer(data)), flush=True)


def abnormal():
    before = errors()
    check(
        d.read(255, 3) == b"\xff" * 3 and errors() == before + 1,
        "invalid register / no wrap",
    )
    check(
        d.io(b"\x00", 2, b"\x03", 1) == d.identity[3:],
        "multiple repeated START / short read",
    )
    d.send(crc(b"\x10\x01" + bytes(4)), 1)
    d.send(crc(struct.pack("<BBI", 16, 1, 524289)), 1)
    check(d.begin(64)[2] == 1, "begin")
    frame = packet(0, 0, bytes(32))
    d.send(frame[:3], 1)
    d.send(frame[:-1], 2)
    d.send(frame[:-1] + bytes([frame[-1] ^ 1]), 2)
    d.send(packet(0, 0, bytes(33)), 1)
    d.send(packet(0, 0, b"x"), 1)
    d.send(packet(1, 0, bytes(32)), 4)
    d.send(packet(0, 0xFFFFFFFF, bytes(32)), 5)
    d.send(crc(b"\x10\x02"), 3)
    check(
        d.status()[20:24] == bytes(4),
        "length, truncation, CRC, order, offset, premature verify",
    )
    d.send(frame)
    d.send(frame)
    check(d.status()[19:24] == bytes([50, 32, 0, 0, 0]), "duplicate")
    d.send(packet(0, 0, b"x" * 32), 4)
    check(d.send(crc(b"\x10\x03"))[2] == 0, "abort")
    print("before process death", d.status().hex(), flush=True)


p = argparse.ArgumentParser()
p.add_argument("firmware", type=Path)
p.add_argument("--bus", type=int, default=0)
p.add_argument("--inputs", type=Path, default=Path("random-inputs"))
a = p.parse_args()
a.inputs.mkdir(exist_ok=True)
d = Device(a.bus)
initial = errors()
for n in [1, 16, 55, 56, 63, 64, 65, 1024, 4096, 16384, 32768, 32767, 8193]:
    path = a.inputs / f"{n}.bin"
    if not path.exists():
        path.write_bytes(os.urandom(n))
    data = path.read_bytes()
    check(len(data) == n, str(path))
    report(str(path), data)
report(str(a.firmware), a.firmware.read_bytes())
check(errors() == initial, "no new errors in normal transfers")
abnormal()
os.close(d.fd)
child = subprocess.run(
    [
        sys.executable,
        "-c",
        f"from rp2040_ctl import *;d=Device({a.bus});d.begin(64);d.send(packet(0,0,bytes(32)));os.kill(os.getpid(),9)",
    ],
    cwd=Path(__file__).resolve().parent,
)
d = Device(a.bus)
check(child.returncode == -9 and d.status()[17] == 1, "SIGKILL during transfer")
time.sleep(5.3)
check(d.status()[17:19] == bytes([3, 6]), "idle timeout")
report("recovery", b"abc")
d.send(crc(b"\x10\x03"))
print("final", d.status().hex(), "error delta", errors() - initial)

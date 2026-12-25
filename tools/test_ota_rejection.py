#!/usr/bin/env python3
"""Destructive to the volatile upload session only. Run on an idle test unit."""
import sys
import time
from pathlib import Path
from ota_client import OtaClient, load_package, INSTALL, ACTIVATE, ABORT
from rp2040_ctl import Device, crc_command, packet

d = Device()
ctl = OtaClient(d)
start = ctl.slots()
if start["pending"] or start["staged"] or start["mode"] != "normal":
    raise ValueError("Stable confirmed application required")
blob, manifest = load_package(sys.argv[1], None)
if manifest["build"] <= start["confirmed_build"]:
    raise ValueError("Use a valid newer signed test package")

def reject(cmd, error):
    s = d.send(crc_command(cmd), error=error, timeout=30)
    print("rejected", hex(cmd), s.hex(), flush=True)
    board = ctl.slots()
    for k in ("confirmed", "active", "pending", "generation", "staged", "image_sha256"):
        if start[k] != board[k]:
            raise ValueError((k, board))

d.begin(len(blob))
d.send(packet(0, 0, blob[:32]))
reject(INSTALL, 8)
time.sleep(5.2)
if d.status()[17:19] != bytes([3,6]):
    raise ValueError("missing transfer timeout")
reject(ACTIVATE, 8)
d.ota_command(ABORT)
for label, index in (("signature",192),("model",0),("payload",-1)):
    bad = bytearray(blob)
    bad[index] ^= 1
    print(label, d.transfer(bytes(bad)), flush=True)
    reject(INSTALL, 9)
    reject(ACTIVATE, 8)
    d.ota_command(ABORT)
print("PASS",ctl.slots())

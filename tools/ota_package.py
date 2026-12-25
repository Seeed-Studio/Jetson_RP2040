#!/usr/bin/env python3
"""J401 v11 Ed25519 package format, host validation and factory assembly."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zlib

PREFIX = "Jetson_RP2040_v1.6"
PAGE = 256
SLOT_BYTES = {0: 0x28000, 2: 0x10000}
HARDWARE = 11
LOAD = 0x20000000
STACK = 0x20042000
HEADER = struct.Struct("<4s5B3x5I32s128x")
SIGNED_BYTES = HEADER.size


def sha256(data):
    return hashlib.sha256(data).digest()


def firmware_version():
    source = Path(__file__).resolve().parents[1] / "inc" / "jetson.h"
    match = re.search(
        r"^#define\s+JETSON_VER\s+(0x[\da-fA-F]+)", source.read_text(), re.M
    )
    if not match:
        raise ValueError("Missing firmware version macro")
    return int(match.group(1), 16)


def validate(data, public_key_bytes):
    """Validate a complete package. The caller must select the permitted role."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not PAGE + 192 <= len(data) <= SLOT_BYTES[0]:
        raise ValueError("Invalid package size")
    product, fmt, role, fw, low, high, build, length, load, msp, entry, digest = (
        HEADER.unpack_from(data)
    )
    if product != b"J401" or fmt != 1 or not 1 <= low <= HARDWARE <= high:
        raise ValueError("Unsupported board or manifest")
    if (
        role not in SLOT_BYTES
        or len(data) > SLOT_BYTES[role]
        or length != len(data) - PAGE
    ):
        raise ValueError("Invalid slot or length")
    if not build or not fw or fw >> 4 > 9 or fw & 15 > 9:
        raise ValueError("Invalid version")
    if any(data[9:12]) or any(data[64:SIGNED_BYTES]):
        raise ValueError("Nonzero reserved bytes")
    if (
        load != LOAD
        or msp != STACK
        or not entry & 1
        or not load + 192 <= entry < load + length
        or struct.unpack_from("<II", data, PAGE) != (msp, entry)
    ):
        raise ValueError("Invalid SRAM vectors")
    try:
        Ed25519PublicKey.from_public_bytes(public_key_bytes).verify(
            data[SIGNED_BYTES:PAGE], data[:SIGNED_BYTES]
        )
    except InvalidSignature as exc:
        raise ValueError("Ed25519 signature mismatch") from exc
    if sha256(data[PAGE:]) != digest:
        raise ValueError("Payload SHA-256 mismatch")
    return dict(
        build=build,
        length=length,
        role=role,
        firmware=fw,
        entry=entry,
        digest=digest.hex(),
    )


def public_bytes(key):
    from cryptography.hazmat.primitives import serialization

    return key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )


def sign(payload, key, build, role=0):
    if role not in SLOT_BYTES or not 192 <= len(payload) <= SLOT_BYTES[role] - PAGE:
        raise ValueError("Image outside slot")
    if not 1 <= build <= 0xFFFFFFFF:
        raise ValueError("Invalid build")
    msp, entry = struct.unpack_from("<II", payload)
    header = HEADER.pack(
        b"J401",
        1,
        role,
        firmware_version(),
        HARDWARE,
        HARDWARE,
        build,
        len(payload),
        LOAD,
        msp,
        entry,
        sha256(payload),
    )
    package = header + key.sign(header) + payload
    validate(package, public_bytes(key))
    return package


def seed(generation, build):
    body = struct.pack("<4sI4BII", b"JM01", generation, 0, 255, 0, 0, build, 0).ljust(
        252, b"\0"
    )
    return body + struct.pack("<I", zlib.crc32(body)) + bytes(PAGE)


def factory(boot, recovery, app, public_key):
    if not 512 <= len(boot) <= 0x10000:
        raise ValueError("Bootloader outside partition")
    rec = validate(recovery, public_key)
    active = validate(app, public_key)
    if rec["role"] != 2 or active["role"] != 0:
        raise ValueError("Factory partition role mismatch")
    flash = bytearray(b"\xff" * 0x72000)  # Do not touch the 56 KiB reserved area.
    for offset, blob in [
        (0, boot),
        (0x10000, recovery),
        (0x20000, app),
        (0x70000, seed(1, active["build"])),
        (0x71000, seed(2, active["build"])),
    ]:
        flash[offset : offset + len(blob)] = blob
    return bytes(flash)


def uf2(data):
    count, rem = divmod(len(data), PAGE)
    if rem or not 1 <= count <= 2048:
        raise ValueError("UF2 must contain 1..2048 complete pages")
    stream = bytearray()
    for i in range(count):
        stream += struct.pack(
            "<8I",
            0x0A324655,
            0x9E5D5157,
            0x2000,
            0x10000000 + i * PAGE,
            PAGE,
            i,
            count,
            0xE48BFF56,
        )
        stream += (
            data[i * PAGE : (i + 1) * PAGE] + bytes(220) + struct.pack("<I", 0x0AB16F30)
        )
    return bytes(stream)


def assemble(out, key, build=5):
    raw = public_bytes(key)
    boot = (out / "bootloader.bin").read_bytes()
    recovery = (out / "recovery.bin").read_bytes()
    app = {i: (out / f"app{i}.bin").read_bytes() for i in (1, 2, 3, 4, build)}
    for image in (boot, recovery, *app.values()):
        if raw not in image:
            raise ValueError("Compiled image does not contain the signing public key")
    rec = sign(recovery, key, 1, 2)
    signed = {i: sign(payload, key, i) for i, payload in app.items()}
    flash = factory(boot, rec, signed[1], raw)
    manifest = dict(
        product="J401",
        hardware=HARDWARE,
        algorithm="Ed25519",
        public_key_sha256=sha256(raw).hex(),
        bootloader_sha256=sha256(boot).hex(),
        recovery=validate(rec, raw),
        apps=[validate(signed[i], raw) for i in app],
    )
    products = {
        "ota_public.bin": raw,
        f"{PREFIX}_factory.bin": flash,
        f"{PREFIX}_factory.uf2": uf2(flash),
        # Release images start on the selected build, not the A1 test fixture.
        f"{PREFIX}.uf2": uf2(factory(boot, rec, signed[build], raw)),
        f"{PREFIX}_bootloader.bin": boot,
        f"{PREFIX}_recovery.bin": recovery,
        f"{PREFIX}_app.bin": app[build],
        f"{PREFIX}.ota": signed[build],
        "images.json": (json.dumps(manifest, indent=2) + "\n").encode(),
    }
    products.update({f"build{i}.ota": blob for i, blob in signed.items()})
    for name, data in products.items():
        (out / name).write_bytes(data)
    (out / "SHA256SUMS").write_text(
        "".join(
            f"{sha256(products[name]).hex()}  {name}\n" for name in sorted(products)
        )
    )


def main():
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--build", type=int, default=5)
    args = parser.parse_args()
    if args.out.resolve() in args.key.resolve().parents:
        parser.error("Private key must be outside the output tree")
    key = load_pem_private_key(args.key.read_bytes(), None)
    if not isinstance(key, Ed25519PrivateKey):
        parser.error("Expected Ed25519 PEM")
    assemble(args.out, key, args.build)


if __name__ == "__main__":
    main()

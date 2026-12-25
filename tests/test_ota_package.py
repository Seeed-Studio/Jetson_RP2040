"""Independent host check of Python packaging and target C verification."""

from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ota_package as ota
from rp2040_ctl import uf2_payload


def payload(n=301):
    return struct.pack("<II", 0x20042000, 0x200000C1) + bytes(n - 8)


def changed(package, i):
    return package[:i] + bytes([package[i] ^ 1]) + package[i + 1 :]


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.raw = ota.public_bytes(self.key)
        self.app = ota.sign(payload(), self.key, 1)
        self.rec = ota.sign(payload(), self.key, 1, 2)

    def test_layout(self):
        flash = ota.factory(bytes(512), self.rec, self.app, self.raw)
        self.assertEqual(len(flash), 0x72000)
        self.assertEqual(uf2_payload(ota.uf2(flash)), flash)
        self.assertEqual(flash[0x10000 : 0x10000 + len(self.rec)], self.rec)
        self.assertEqual(flash[0x20000 : 0x20000 + len(self.app)], self.app)
        self.assertEqual(flash[0x48000:0x70000], b"\xff" * 0x28000)
        for gen, offset in enumerate((0x70000, 0x71000), 1):
            body = flash[offset : offset + 252]
            self.assertEqual(
                struct.unpack_from("<4sI4BII", body), (b"JM01", gen, 0, 255, 0, 0, 1, 0)
            )
            self.assertEqual(
                struct.unpack_from("<I", flash, offset + 252)[0], zlib.crc32(body)
            )
            self.assertEqual(flash[offset + 256 : offset + 512], bytes(256))
        with self.assertRaises(ValueError):
            ota.factory(bytes(65537), self.rec, self.app, self.raw)
        with self.assertRaises(ValueError):
            ota.factory(bytes(512), self.app, self.rec, self.raw)
        for role, limit in ota.SLOT_BYTES.items():
            with self.assertRaises(ValueError):
                ota.sign(payload(limit - 255), self.key, 2, role)

    def test_verifiers(self):
        cases = [
            (self.app, 0, True),
            (self.app, 2, False),
            (self.rec, 2, True),
            (self.rec, 0, False),
        ]
        for role, limit in ota.SLOT_BYTES.items():
            cases.append(
                (ota.sign(payload(limit - 256), self.key, 22, role), role, True)
            )
        bad = [self.app + b"X", ota.sign(payload(), Ed25519PrivateKey.generate(), 1)]
        bad.extend(
            self.app[:i] for i in [0, 1, 191, 192, 255, 256, 257, len(self.app) - 1]
        )
        bad.extend(
            changed(self.app, i)
            for i in [0, 4, 5, 6, 8, 12, 16, 20, 24, 28, 32, 192, 254, 256, 260, 500]
        )
        # Re-sign invalid fields to test format validation even with a trusted signer.
        for index, value in [
            (0, b"J400"),
            (7, b"\x0c"),
            (8, b"\x0a"),
            (9, b"\x01"),
            (12, bytes(4)),
            (16, b"\xff" * 4),
            (20, bytes(4)),
            (24, bytes(4)),
            (28, bytes(4)),
            (32, bytes(32)),
            (64, b"X"),
        ]:
            header = bytearray(self.app[:192])
            header[index : index + len(value)] = value
            bad.append(bytes(header) + self.key.sign(bytes(header)) + self.app[256:])
        cases.extend((pkg, 0, False) for pkg in bad)
        stream = bytearray()
        for data, role, expected in cases:
            try:
                result = ota.validate(data, self.raw)["role"] == role
            except ValueError:
                result = False
            self.assertEqual(result, expected)
            stream += f"{role} {int(expected)} {len(data)}\n".encode() + data
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "ota_key.h").write_text(
                "static const uint8_t ota_public_key[32]={"
                + ",".join(map(str, self.raw))
                + "};\n"
            )
            binary = out / "test"
            subprocess.run(
                [
                    "gcc",
                    "-O1",
                    "-std=c11",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all",
                    "-no-pie",
                    f"-I{tmp}",
                    "-Iinc",
                    "-Ivendor",
                    "tests/image_host.c",
                    "src/image.c",
                    "vendor/sha256.c",
                    "vendor/monocypher/monocypher.c",
                    "vendor/monocypher/monocypher-ed25519.c",
                    "-o",
                    str(binary),
                ],
                cwd=ROOT,
                check=True,
            )
            subprocess.run([str(binary)], input=stream, check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)

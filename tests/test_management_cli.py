"""Offline tests for the operator tool. No I2C hardware required."""
import struct
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from rp2040_ctl import Device, uf2_payload


def page(index):
    header = struct.pack(
        "<8I", 0x0A324655, 0x9E5D5157, 0x2000, 0x10000000 + index * 256,
        256, index, 2, 0xE48BFF56,
    )
    return header + bytes([index]) * 256 + bytes(220) + struct.pack("<I", 0x0AB16F30)


class ManagementTests(unittest.TestCase):
    def test_pages(self):
        raw = page(0) + page(1)
        self.assertEqual(uf2_payload(raw), bytes(256) + bytes([1]) * 256)
        for invalid in (b"", raw[:-1], raw[:512], page(1) + page(0),
                        page(0) * 2, bytes(512 * 2049)):
            with self.assertRaises(ValueError):
                uf2_payload(invalid)
        for offset in (0, 4, 8, 12, 16, 20, 24, 28, 508):
            corrupt = bytearray(raw)
            corrupt[512 + offset] ^= 1
            with self.assertRaises(ValueError):
                uf2_payload(corrupt)

    def test_session_guard(self):
        for capability, state in [(0, 0), (4, 1), (4, 4), (4, 255)]:
            device = Mock()
            status = bytearray(64)
            status[7], status[17] = capability, state
            device.status.return_value = status
            with self.assertRaises(ValueError):
                Device.begin(device, 256)
            device.send.assert_not_called()
        for state in (0, 2, 3):
            device = Mock()
            status = bytearray(64)
            status[7], status[17] = 4, state
            device.status.return_value = status
            Device.begin(device, 256)
            device.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()

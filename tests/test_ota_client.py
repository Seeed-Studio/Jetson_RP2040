"""Control-plane tests. I2C and cryptographic package loading are mocked."""

import io
import json
import struct
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import rp2040_ctl as ctl
import ota_client as ota


def snapshot(active=0, confirmed=0, pending=255, mode=0, staged=255, digest=1):
    raw = bytearray(96)
    raw[:6] = b"J401\x0b\x01"
    raw[6:11] = bytes([active, confirmed, pending, int(mode == 1), mode])
    raw[14] = staged
    struct.pack_into("<4I", raw, 16, active + 1, confirmed + 1, (pending + 1) % 256, 2)
    raw[32:64] = bytes([active]) * 32
    raw[64:96] = bytes([digest]) * 32
    return bytes(raw)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.d = Mock()
        self.status = bytearray(64)
        self.status[:4] = b"JR\x01\x16"
        self.status[5] = self.status[14] = 2
        self.status[7] = 15
        self.d.status.return_value = self.status
        self.d.transfer.return_value = {"host": "00" * 32, "bytes_per_second": 5000}
        fixture = (b"payload", dict(digest="01" * 32, build=2, firmware=0x16))
        loader = patch("ota_client.load_package", return_value=fixture)
        self.loader = loader.start()
        self.addCleanup(loader.stop)

    def invoke(self, cmd, *reads):
        self.d.read.side_effect = reads
        args = SimpleNamespace(
            command=cmd, file="firmware.ota", public_key=None, json=True
        )
        return ctl.run(self.d, args, None)

    def test_install_flow(self):
        for before in (snapshot(), snapshot(active=2, confirmed=2, mode=2)):
            with self.subTest(before=before[:11]):
                self.d.reset_mock()
                installed = bytearray(before)
                installed[14] = 1
                pending = bytearray(before)
                pending[8] = 1
                struct.pack_into("<I", pending, 24, 2)
                result = self.invoke("upgrade", before, installed, pending)
                self.assertEqual(result["pending"], "B")
                self.assertEqual(result["active"], result["confirmed"])
                self.d.transfer.assert_called_once()
                self.assertEqual(
                    self.d.ota_command.call_args_list,
                    [call(0x11), call(0x12), call(0x13)],
                )

    def test_invalid_destination_and_missing_capability(self):
        for bad in (
            b"????" + snapshot()[4:],
            snapshot()[:-1],
            snapshot(active=22),
            snapshot(pending=1),
            snapshot(mode=1),
            snapshot(staged=1),
        ):
            with self.assertRaises(ValueError):
                self.invoke("upgrade", bad)
        self.status[7] = 7
        with self.assertRaises(ValueError):
            self.invoke("upgrade")
        self.d.transfer.assert_not_called()
        self.d.ota_command.assert_not_called()

    def test_invalid_signature_or_version(self):
        self.loader.side_effect = [
            ValueError("bad signature"),
            (b"", dict(firmware=0x17)),
        ]
        for i in range(2):
            with self.assertRaises(ValueError):
                self.invoke("upgrade", snapshot())
        self.d.transfer.assert_not_called()
        self.d.ota_command.assert_not_called()

    def test_bad_readback_never_activates(self):
        for wrong in (snapshot(staged=0), snapshot(staged=1, digest=0)):
            with self.assertRaises(ValueError):
                self.invoke("upgrade", snapshot(), wrong)
        self.assertNotIn(call(ota.ACTIVATE), self.d.ota_command.call_args_list)

    def test_abort_rollback_recovery_verify(self):
        self.invoke("abort", snapshot(staged=1), snapshot())
        self.invoke("rollback", snapshot(pending=1), snapshot())
        self.invoke("recovery", snapshot(), snapshot(pending=2))
        self.invoke("verify", snapshot(), snapshot(digest=0))
        self.assertEqual(
            self.d.ota_command.call_args_list,
            [call(0x15), call(0x16), call(0x17), call(0x12)],
        )
        with self.assertRaises(ValueError):
            self.invoke("verify", snapshot(), snapshot(digest=1))

    def test_trial_confirm(self):
        trial = snapshot(active=1, pending=1, mode=1)
        for wrong in (snapshot(), snapshot(pending=1, mode=1)):
            with self.assertRaises(ValueError):
                self.invoke("confirm", wrong)
        self.status[5] = 0
        with self.assertRaises(ValueError):
            self.invoke("confirm", trial)
        self.status[5] = 2
        self.invoke("confirm", trial, snapshot(active=1, confirmed=1))
        self.d.ota_command.assert_called_once_with(0x14, b"\x02\0\0\0")

    def test_result_banner(self):
        result = dict(pending="B", pending_build=6, confirmed="B", confirmed_build=6)
        for cmd, text in (("upgrade", "ACTIVATION PENDING"), ("confirm", "SUCCESS (CONFIRMED)")):
            argv = ["rp2040-ctl", cmd] + (["file.ota"] if cmd == "upgrade" else [])
            with patch.object(sys, "argv", argv), patch.object(ctl, "Device"), patch.object(
                ctl, "run", return_value=result
            ), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctl.main(), 0)
                self.assertIn(text, out.getvalue().splitlines()[-1])
                self.assertIn("Build 006", out.getvalue())
                self.assertNotIn("pending_build", out.getvalue())

    def test_slot_summary(self):
        self.d.read.return_value = snapshot(active=1, pending=1, mode=1)
        for flags in ([], ["--verbose"]):
            with patch.object(sys, "argv", ["rp2040-ctl", "slots", *flags]), patch.object(
                ctl, "Device", return_value=self.d
            ), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctl.main(), 0)
            if flags:
                self.assertIn("image_sha256:", out.getvalue())
            else:
                self.assertEqual(out.getvalue().splitlines(), [
                    "Boot mode: trial (attempt 1)", "Slot A: confirmed",
                    "Slot B: running, pending",
                ])
        self.d.ota_command.assert_not_called()

    def test_read_only_json(self):
        self.d.read.return_value = snapshot()
        for cmd in ("version", "slots", "info", "status", "logs"):
            with patch.object(sys, "argv", ["rp2040-ctl", "--json", cmd]), patch.object(
                ctl, "Device", return_value=self.d
            ), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(ctl.main(), 0)
                self.assertEqual(json.loads(out.getvalue())["build"], 1)
        self.d.ota_command.assert_not_called()

    @patch("rp2040_ctl.time.sleep")
    def test_poll_busy_does_not_retransmit(self, sleep):
        dev = Mock()
        dev.read.side_effect = [b"\xff", b"\xff\0\x04\0", b"\0\0\x02\0"]
        frame = ctl.crc_command(ota.INSTALL)
        ctl.Device.send(dev, frame, timeout=30)
        dev.io.assert_called_once_with(frame)
        self.assertEqual(sleep.call_count, 2)

    def test_no_retry_on_ioctl_error(self):
        dev = Mock()
        dev.read.side_effect = [b"\0", TimeoutError("controller")]
        with self.assertRaises(TimeoutError):
            ctl.Device.send(dev, ctl.crc_command(ota.INSTALL))
        dev.io.assert_called_once()


if __name__ == "__main__":
    unittest.main()

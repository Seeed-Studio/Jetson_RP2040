"""Jetson side of the J401 signed, deferred-activation protocol."""

import struct
import sys
import time
from pathlib import Path

INSTALL, VERIFY, ACTIVATE, CONFIRM, ABORT, ROLLBACK, RECOVERY = range(0x11, 0x18)
SLOTS = {0: "A", 1: "B", 2: "Recovery", 255: None}
MODES = {0: "normal", 1: "trial", 2: "recovery", 3: "deferred-rollback"}
STATES = {0: "idle", 1: "installed", 2: "pending", 3: "verified"}
MAX_PACKAGE = 160 * 1024
SAFE_BOOT = "Wait for a safe power cycle after shutting down Jetson. No reset sent."


def parse_slots(raw):
    if len(raw) != 96 or raw[:6] != b"J401\x0b\x01":
        raise ValueError("Unsupported product, board revision or bootloader")
    if (
        raw[6] not in (0, 1, 2)
        or raw[7] not in (0, 1, 2)
        or raw[8] not in SLOTS
        or raw[14] not in (0, 1, 255)
        or raw[10] not in MODES
        or raw[11] not in STATES
    ):
        raise ValueError("Invalid boot or OTA state")
    build, confirmed, pending, generation = struct.unpack_from("<4I", raw, 16)
    return dict(
        product="J401",
        hw_revision=raw[4],
        bootloader=raw[5],
        active=SLOTS[raw[6]],
        confirmed=SLOTS[raw[7]],
        pending=SLOTS[raw[8]],
        trial_count=raw[9],
        mode=MODES[raw[10]],
        ota_status=STATES[raw[11]],
        last_ota_error=raw[12],
        reason=raw[13],
        staged=SLOTS[raw[14]],
        build=build,
        confirmed_build=confirmed,
        pending_build=pending,
        generation=generation,
        image_sha256=raw[32:64].hex(),
        verified_sha256=raw[64:].hex(),
    )


def load_package(path, public_key):
    # Verify locally against a provisioned key, never a key from the package.
    from ota_package import validate

    keypath = (
        Path(public_key)
        if public_key
        else Path(__file__).resolve().with_name("ota_public.bin")
    )
    with keypath.open("rb") as f:
        key = f.read(33)
    if len(key) != 32:
        raise ValueError("Expected raw 32-byte Ed25519 public key")
    with open(path, "rb") as f:
        data = f.read(MAX_PACKAGE + 1)
    if not 256 < len(data) <= MAX_PACKAGE:
        raise ValueError("Package outside application slot bounds")
    header = validate(data, key)
    if header["role"] != 0:
        raise ValueError("Online update requires a signed application")
    return data, header


def report_progress(sent, size, elapsed):
    if sent == size or sent % 4096 == 0:
        print(
            f"SRAM {sent}/{size} bytes ({sent * 100 // size}%), "
            f"{sent / max(elapsed, 1e-6):.0f} B/s",
            file=sys.stderr,
            flush=True,
        )


class OtaClient:
    def __init__(self, device):
        self.device = device

    def slots(self, status=None):
        if status is None:
            status = self.device.status()
        if not status[7] & 8:
            raise ValueError("Missing OTA capability. Factory deployment required.")
        return parse_slots(self.device.read(0x40, 96))

    def upgrade(self, args, before, firmware):
        if (
            before["mode"] not in ("normal", "recovery")
            or before["pending"]
            or before["staged"]
        ):
            raise ValueError("Resolve the current trial, stage or pending update first")
        if before["mode"] == "normal" and before["active"] != before["confirmed"]:
            raise ValueError("Normal boot without matching confirmed slot")
        data, manifest = load_package(args.file, args.public_key)
        if manifest["firmware"] != firmware:
            raise ValueError("Package firmware version incompatible with device")
        started = time.monotonic()
        if not args.json:
            print("Uploading and verifying signed firmware...", file=sys.stderr, flush=True)
        result = self.device.transfer(
            data, progress=report_progress if not args.json and args.verbose else None
        )
        self.device.ota_command(INSTALL)
        self.device.ota_command(VERIFY)
        verified = self.slots()
        target = verified["staged"]
        if (
            verified["verified_sha256"] != manifest["digest"]
            or verified["active"] != before["active"]
            or verified["confirmed"] != before["confirmed"]
            or target not in ("A", "B")
            or target in (before["confirmed"], before["active"])
        ):
            raise ValueError("Unexpected target or Flash digest. Activation withheld.")
        self.device.ota_command(ACTIVATE)
        after = self.slots()
        if (
            after["pending"] != target
            or after["pending_build"] != manifest["build"]
            or after["confirmed"] != before["confirmed"]
            or after["active"] != before["active"]
        ):
            raise ValueError(
                "Unexpected pending metadata. Inspect slots before power cycling."
            )
        after.update(
            package_sha256=result["host"],
            payload_sha256=manifest["digest"],
            transfer_bytes=len(data),
            bytes_per_second=result["bytes_per_second"],
            upgrade_seconds=time.monotonic() - started,
            next_step=SAFE_BOOT,
        )
        return after

    def execute(self, args, status):
        before = self.slots(status)
        cmd = args.command
        if cmd == "slots":
            return before
        if cmd == "logs":
            # The device exposes the latest boot/OTA event, not a durable time series.
            return dict(
                before,
                uptime=int.from_bytes(status[8:12], "little"),
                i2c_errors=int.from_bytes(status[12:14], "little"),
                watchdog_reason=status[6],
                transfer_error=status[18],
                scope="latest device snapshot",
            )
        if cmd == "upgrade":
            return self.upgrade(args, before, status[3])
        if cmd == "confirm":
            if (
                before["mode"] != "trial"
                or before["active"] != before["pending"]
                or before["build"] != before["pending_build"]
                or not (status[5] & status[14] & 2)
            ):
                raise ValueError("No powered, matching trial to confirm")
            self.device.ota_command(CONFIRM, struct.pack("<I", before["build"]))
            after = self.slots()
            if (
                after["confirmed"] != before["active"]
                or after["confirmed_build"] != before["build"]
                or after["pending"]
            ):
                raise ValueError("Trial confirmation did not commit")
            return after
        if cmd == "rollback" and not before["pending"]:
            raise ValueError("No unconfirmed candidate for rollback")
        if cmd == "abort" and before["mode"] == "trial":
            raise ValueError("Use rollback for an active trial")
        if cmd == "recovery" and (
            before["mode"] != "normal" or before["pending"] or before["staged"]
        ):
            raise ValueError("Recovery requires a stable confirmed boot")
        opcode = {
            "verify": VERIFY,
            "abort": ABORT,
            "rollback": ROLLBACK,
            "recovery": RECOVERY,
        }[cmd]
        self.device.ota_command(opcode)
        after = self.slots()
        if cmd == "verify":
            if (
                not before["staged"]
                and not before["pending"]
                and before["image_sha256"] != after["verified_sha256"]
            ):
                raise ValueError("Active Flash digest mismatch")
            after["signature_and_flash_verified"] = True
        if cmd == "recovery" and after["pending"] != "Recovery":
            raise ValueError("Recovery request did not commit")
        if cmd in ("abort", "rollback") and after["pending"]:
            raise ValueError("Pending boot request remains")
        if cmd in ("rollback", "recovery"):
            after["next_step"] = SAFE_BOOT
        return after

#!/usr/bin/env python3
import argparse, binascii, ctypes as c, fcntl, hashlib, json, os, struct, sys, time
from pathlib import Path


class Msg(c.Structure):
    _fields_ = [
        ("addr", c.c_uint16),
        ("flags", c.c_uint16),
        ("length", c.c_uint16),
        ("data", c.c_void_p),
    ]


class Transaction(c.Structure):
    _fields_ = [("msgs", c.POINTER(Msg)), ("count", c.c_uint32)]


def crc(data):
    return data + struct.pack("<H", binascii.crc_hqx(data, 65535))


def packet(seq, offset, data):
    return crc(struct.pack("<BHIB", 32, seq, offset, len(data)) + data)


def identify(data):
    if data[:3] != b"JR\x01":
        raise ValueError("Unexpected identity/protocol " + data.hex())


def uf2_payload(raw):
    """Accept only contiguous RP2040 flash images emitted by this project."""
    count, remainder = divmod(len(raw), 512)
    if remainder or not 1 <= count <= 2048:
        raise ValueError("Invalid UF2 length for 512 KiB flash")
    payload = bytearray()
    for i in range(count):
        block = raw[i * 512 : (i + 1) * 512]
        expected = (
            0x0A324655,
            0x9E5D5157,
            0x2000,
            0x10000000 + 256 * i,
            256,
            i,
            count,
            0xE48BFF56,
        )
        if (
            struct.unpack_from("<8I", block) != expected
            or struct.unpack_from("<I", block, 508)[0] != 0x0AB16F30
        ):
            raise ValueError(f"Invalid RP2040 UF2 block {i}")
        payload.extend(block[32:288])
    # UF2 does not encode the unpadded BIN length. Preserve the full last page.
    return bytes(payload)


def load_payload(path):
    uf2 = path.lower().endswith(".uf2")
    with open(path, "rb") as f:
        raw = f.read((1048576 if uf2 else 524288) + 1)
    if uf2:
        return uf2_payload(raw)
    if not 1 <= len(raw) <= 524288:
        raise ValueError("Size outside 1..524288")
    return raw


def crc_command(cmd, payload=b""):
    return crc(bytes([0x10, cmd]) + payload)


ERRORS = (
    "OK",
    "length",
    "CRC",
    "transfer state",
    "sequence",
    "offset",
    "timeout",
    "command",
    "OTA state",
    "invalid signed package",
    "flash write",
    "metadata",
    "build",
    "wrong boot mode",
    "readback",
    "power",
)


class Device:
    def __init__(self, bus=0, addr=0x42):
        if not 8 <= addr < 120 or bus < 0:
            raise ValueError("Invalid bus or address")
        if os.path.exists(f"/sys/bus/i2c/devices/{bus}-{addr:04x}/driver"):
            raise ValueError("Kernel driver bound")
        self.fd = os.open(f"/dev/i2c-{bus}", os.O_RDWR)
        fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addr = addr
        fcntl.ioctl(self.fd, 0x703, addr)
        self.identity = self.io(4)
        identify(self.identity)

    def io(self, *parts):
        buffers = [c.create_string_buffer(x) for x in parts]
        msgs = (Msg * len(parts))(
            *(
                Msg(
                    self.addr,
                    int(isinstance(x, int)),
                    x if isinstance(x, int) else len(x),
                    c.addressof(b),
                )
                for x, b in zip(parts, buffers)
            )
        )
        start = time.monotonic()
        if fcntl.ioctl(self.fd, 0x707, Transaction(msgs, len(parts))) != len(parts):
            raise OSError("Short I2C transaction")
        if time.monotonic() - start > 1:
            raise TimeoutError("I2C exceeded 1 s")
        return buffers[-1].raw

    def read(self, reg, n):
        return self.io(bytes([reg]), n)

    def status(self):
        data = self.read(0, 64)
        identify(data)
        if data[:4] != self.identity:
            raise ValueError("Identity changed")
        return data

    def send(self, frame, error=0, timeout=1):
        before = self.read(15, 1)[0]
        self.io(frame)
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            if timeout > 1:
                time.sleep(0.01)
            s = self.read(15, 13)
            if s[0] not in (before, (before + 1) % 256):
                raise ValueError("Concurrent writer or board restart")
            if s[2] != 4 and s[0] == (before + 1) % 256:
                if s[3] != error:
                    reason = ERRORS[s[3]] if s[3] < len(ERRORS) else "unknown"
                    raise ValueError(
                        f"RP2040 error {s[3]} ({reason}), status {s.hex()}"
                    )
                return s
        raise TimeoutError("No command acknowledgement")

    def ota_command(self, cmd, payload=b""):
        return self.send(crc_command(cmd, payload), timeout=30)

    def begin(self, n):
        status = self.status()
        if not status[7] & 4:
            raise ValueError("No transfer capability")
        if status[17] not in (0, 2, 3):
            raise ValueError("Transfer active or busy; wait for completion or expiry")
        return self.send(crc(struct.pack("<BBI", 16, 1, n)))

    def transfer(self, data, progress=None):
        if not 1 <= len(data) <= 524288:
            raise ValueError("Size outside 1..524288")
        start = time.monotonic()
        self.begin(len(data))
        for seq, i in enumerate(range(0, len(data), 32)):
            s = self.send(packet(seq, i, data[i : i + 32]))
            received = int.from_bytes(s[5:9], "little")
            if received != min(i + 32, len(data)):
                raise ValueError("Wrong offset")
            if progress:
                progress(received, len(data), time.monotonic() - start)
        self.send(crc(b"\x10\x02"))
        s = self.status()
        elapsed = time.monotonic() - start
        digest = hashlib.sha256(data).digest()
        result = dict(
            size=len(data),
            seconds=elapsed,
            bytes_per_second=len(data) / elapsed,
            host=digest.hex(),
            rp2040=s[32:].hex(),
        )
        if s[17:20] != bytes([2, 0, 100]) or digest != s[32:]:
            raise ValueError(result)
        return result


def decode(s):
    level = lambda bit: "HIGH" if s[5] & (1 << bit) else "LOW"
    return dict(
        device="Jetson RP2040",
        firmware=f"V{s[3]>>4}.{s[3]&15}",
        protocol=s[2],
        system=s[4],
        power_enable=level(1),
        reset_n=level(2),
        gpio6_raw=level(0),
        acok=level(3),
        force_off_n=level(4),
        button_n=level(5),
        output_latch=s[14],
        watchdog_reason=s[6],
        capabilities=s[7],
        uptime=int.from_bytes(s[8:12], "little"),
        errors=int.from_bytes(s[12:14], "little"),
        transfer_state=s[17],
        transfer_error=s[18],
        progress=s[19],
        received=int.from_bytes(s[20:24], "little"),
        total=int.from_bytes(s[24:28], "little"),
    )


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


OTA_COMMANDS = (
    "slots",
    "upgrade",
    "verify",
    "confirm",
    "rollback",
    "abort",
    "logs",
    "recovery",
)


def run(d, args, payload):
    status = d.status()
    if args.command == "transfer-test":
        data = d.transfer(payload)
        data["mode"] = "SRAM only"
        data["format"] = "uf2-pages" if args.file.lower().endswith(".uf2") else "raw"
        return data

    data = decode(status)
    if args.command in OTA_COMMANDS:
        return OtaClient(d).execute(args, status)

    if args.command in ("info", "status", "version", "monitor") and status[7] & 8:
        data.update(OtaClient(d).slots(status))
    if args.command == "version":
        fields = ("firmware", "build", "bootloader")
        return {k: data[k] for k in fields if k in data}
    if args.command in ("uptime", "errors"):
        return {args.command: data[args.command]}
    return data


def format_slots(data):
    """Show boot roles, not an inferred health check of inactive images."""
    mode = data["mode"]
    if mode == "trial":
        mode += f" (attempt {data['trial_count']})"
    lines = [f"Boot mode: {mode}"]
    for slot in ("A", "B", "Recovery"):
        roles = [
            label for field, label in (
                ("active", "running"), ("confirmed", "confirmed"),
                ("pending", "pending"), ("staged", "staged"),
            ) if data[field] == slot
        ]
        if slot == "Recovery" and not roles:
            continue
        name = "Recovery" if slot == "Recovery" else f"Slot {slot}"
        lines.append(f"{name}: {', '.join(roles) or 'inactive'}")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(
        description="J401 RP2040 management. Upgrade stages a signed package for a future safe boot."
    )
    p.add_argument("--bus", type=int, default=0)
    p.add_argument("--addr", type=lambda x: int(x, 0), default=0x42)
    p.add_argument("--json", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true", help="Show full metadata and upgrade progress")
    p.add_argument("--public-key", help="Trusted OTA verification key path")
    p.add_argument(
        "command",
        choices=[
            "info",
            "version",
            "status",
            "uptime",
            "errors",
            "monitor",
            "transfer-test",
            *OTA_COMMANDS,
        ],
    )
    p.add_argument("file", nargs="?")
    a = p.parse_args()
    if (a.command in ("transfer-test", "upgrade")) != bool(a.file):
        p.error(
            "transfer-test and upgrade require one file. Other commands take no file."
        )
    try:
        payload = load_payload(a.file) if a.command == "transfer-test" else None
        d = Device(a.bus, a.addr)
        while True:
            data = run(d, a, payload)
            if a.json:
                output = json.dumps(data)
            elif a.command == "slots" and not a.verbose:
                output = format_slots(data)
            else:
                output = "\n".join(f"{k}: {v}" for k, v in data.items())
            if not a.json and a.command in ("upgrade", "confirm"):
                if a.verbose:
                    print(output)
                if a.command == "upgrade":
                    output = (
                        f"Slot {data['pending']} | Build {data['pending_build']:03d} | Flash verified\n"
                        "Shut down Jetson, power cycle the board, then check and confirm.\n"
                        "=== RP2040 OTA RESULT: STAGED SUCCESSFULLY (ACTIVATION PENDING) ==="
                    )
                else:
                    output = (
                        f"Slot {data['confirmed']} | Build {data['confirmed_build']:03d}\n"
                        "=== RP2040 OTA RESULT: SUCCESS (CONFIRMED) ==="
                    )
            print(output, flush=True)
            if a.command != "monitor":
                return 0
            time.sleep(1)
    except (ValueError, OSError, ImportError) as e:
        print(json.dumps(dict(error=str(e))) if a.json else str(e), file=sys.stderr)
        if not a.json and a.command in ("upgrade", "confirm"):
            print("=== RP2040 OTA RESULT: COMMAND FAILED (CHECK SLOTS) ===", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

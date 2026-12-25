"""Cross-check the raw image, ELF load addresses, UF2 blocks and uncached SWD dump."""

import hashlib, struct, subprocess, sys, tempfile
from pathlib import Path


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


base = sys.argv[1]
data = Path(base + ".bin").read_bytes()
check(0 < len(data) <= 512 * 1024, "physical capacity")
with tempfile.TemporaryDirectory() as tmp:
    output = Path(tmp) / "elf.bin"
    subprocess.run(
        ["arm-none-eabi-objcopy", "-O", "binary", base + ".elf", str(output)],
        check=True,
    )
    check(output.read_bytes() == data, "ELF load image")
uf2 = Path(base + ".uf2").read_bytes()
check(len(uf2) == 512 * ((len(data) + 255) // 256), "UF2 length")
for i in range(len(uf2) // 512):
    block = uf2[i * 512 : (i + 1) * 512]
    header = struct.unpack_from("<8I", block)
    check(
        header
        == (
            0x0A324655,
            0x9E5D5157,
            0x2000,
            0x10000000 + i * 256,
            256,
            i,
            len(uf2) // 512,
            0xE48BFF56,
        ),
        "UF2 header",
    )
    check(
        block[32:288] == data[i * 256 : i * 256 + 256].ljust(256, b"\0"), "UF2 payload"
    )
    check(block[-4:] == struct.pack("<I", 0x0AB16F30), "UF2 trailer")
print("PASS ELF/BIN/UF2", len(data), hashlib.sha256(data).hexdigest())
if len(sys.argv) > 2:
    check(Path(sys.argv[2]).read_bytes()[: len(data)] == data, "SWD readback")
    print("PASS SWD", len(data))

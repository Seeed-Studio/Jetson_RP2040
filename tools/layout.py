"""Derive both scripts from SDK 1.3.0 and fail closed on layout changes."""
from pathlib import Path
import sys
sdk, out = map(Path, sys.argv[1:])
link = sdk / "src/rp2_common/pico_standard_link"
boot = (link / "memmap_copy_to_ram.ld").read_text()
app = (link / "memmap_no_flash.ld").read_text()

def change(script, old, new):
    if script.count(old) != 1:
        raise ValueError("unexpected SDK layout: " + old)
    return script.replace(old, new)

boot = change(boot, "LENGTH = 2048k", "LENGTH = 64k")
# Keep boot data and code strictly above the largest possible SRAM payload.
boot = change(boot, "0x20000000, LENGTH = 256k", "0x20028000, LENGTH = 80k")
boot += """
__ram_text_source__ = LOADADDR(.text) + 0x03000000;
__etext = LOADADDR(.data) + 0x03000000;
__scratch_x_source__ = LOADADDR(.scratch_x) + 0x03000000;
ASSERT(__flash_binary_end <= 0x10010000, "bootloader overflow")
"""
(out / "bootloader.ld").write_text(boot)
# This image is entered through MSP/Reset, not the ROM RAM-UF2 entry.
app = change(app, "KEEP (*(.vectors))", "")
app = change(app, "__reset_start = .;", "KEEP (*(.vectors))\n        __reset_start = .;")
app = change(app, "*(.scratch_x.*)", "")
app = change(app, "__data_start__ = .;", "__data_start__ = .;\n        *(.scratch_x.*)")
app = change(app, "LENGTH = 256k", "LENGTH = 240k")
app = change(app, "__binary_info_header_end - __logical_binary_start <= 256",
             "__vectors == 0x20000000")
app = app.replace("Binary info must be in first 256 bytes of the binary","invalid vector location")
for name, limit in (("recovery",0xff00), ("app",0x27f00)):
    (out / (name+".ld")).write_text(app+f"""
ASSERT(__data_end__ - 0x20000000 <= {limit}, "signed payload overflow")
ASSERT(SIZEOF(.scratch_x) + SIZEOF(.scratch_y) == 0, "nonflat payload")
ASSERT(__HeapLimit <= 0x2003c000, "stack reserve violated")
""")

"""Verify signed products, ELF load images and optional post-test SWD snapshots."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from ota_package import PREFIX, validate, factory, sha256

if not __debug__:
    raise RuntimeError('Do not disable verification assertions')
root = Path(sys.argv[1])
read = lambda name: (root / name).read_bytes()
key = read('ota_public.bin')
manifest = json.loads(read('images.json'))
assert sha256(key).hex() == manifest['public_key_sha256']
flash = read(PREFIX + '_factory.bin')
uf2 = read(PREFIX + '_factory.uf2')
assert len(uf2) == 2 * len(flash) == 0xe4000
for i in range(len(flash) // 256):
    b = uf2[i*512:i*512+512]
    assert struct.unpack_from('<8I', b) == (
        0x0a324655, 0x9e5d5157, 8192, 0x10000000+i*256, 256, i, 1824, 0xe48bff56)
    assert b[32:288] == flash[256*i:256*i+256]
    assert struct.unpack_from('<I', b, 508)[0] == 0x0ab16f30

def check_elf(name, data):
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / 'raw'
        subprocess.run(['arm-none-eabi-objcopy', '-O', 'binary',
                        root / (name + '.elf'), target], check=True)
        assert target.read_bytes() == data
        print('PASS ELF', name, len(data), sha256(data).hex())

boot = read(PREFIX + '_bootloader.bin')
assert sha256(boot).hex() == manifest['bootloader_sha256']
check_elf('bootloader', boot)
rec = flash[65536:65536+256+manifest['recovery']['length']]
assert validate(rec, key) == manifest['recovery']
assert rec[256:] == read(PREFIX + '_recovery.bin')
check_elf('recovery', rec[256:])
for info in manifest['apps']:
    n = info['build']
    blob = read(f'build{n}.ota')
    assert validate(blob, key) == info
    check_elf(f'app{n}', blob[256:])
assert blob == read(PREFIX + '.ota')
assert blob[256:] == read(PREFIX + '_app.bin')
assert flash == factory(boot, rec, read('build1.ota'), key)
release = root / (PREFIX + '.uf2')
if release.exists():
    from rp2040_ctl import uf2_payload
    assert uf2_payload(release.read_bytes()) == factory(boot, rec, blob, key)
    print('PASS release UF2, confirmed slot A build', n)
print('PASS UF2, factory layout, signatures and hashes')
if len(sys.argv) > 2:
    original, final = [Path(p).read_bytes() for p in sys.argv[2:4]]
    assert len(original) == len(final) == 524288
    assert final[:0x20000] == flash[:0x20000]
    assert final[0x72000:] == original[0x72000:]
    for addr, build in zip((0x20000, 0x48000), sys.argv[4:6]):
        blob = read(f'build{int(build)}.ota')
        assert final[addr:addr+len(blob)] == blob
        print('PASS SWD slot', hex(addr), build)
    records = []
    for addr in range(0x70000, 0x72000, 512):
        page = final[addr:addr+512]
        if page == b'\xff'*512:
            continue
        assert page[:4] == b'JM01' and page[256:] == bytes(256)
        assert zlib.crc32(page[:252]) == struct.unpack_from('<I', page, 252)[0]
        records.append(struct.unpack_from('<I4BII', page, 4))
    print('journal', sorted(records))
    newest = max(records)
    assert newest[2] == 255 and newest[5] == int(sys.argv[4+newest[1]])
    print('PASS boot, Recovery, reserved, journal')

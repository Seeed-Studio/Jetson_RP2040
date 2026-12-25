"""Replay the recorded board campaign without accessing hardware."""
from pathlib import Path
import hashlib
import json
import re
import sys

if not __debug__:
    raise RuntimeError("Assertions required")
root = Path(sys.argv[1])
fw = root / 'firmware'
manifest = json.loads((fw / 'images.json').read_text())
images = {x['build']: x['digest'] for x in manifest['apps']}
boots, updates, confirms, identifiers = [], [], [], []
for file in ('redeploy-trip', 'rollback', 'recovery'):
    lines = (root / 'logs' / (file + '.log')).read_text().splitlines()
    for line in lines:
        if re.fullmatch(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', line):
            identifiers.append(line)
        if not line.startswith('{'):
            continue
        s = json.loads(line)
        recovery = s['active'] == 'Recovery'
        digest = manifest['recovery']['digest'] if recovery else images[s['build']]
        assert s['image_sha256'] == digest and s['last_ota_error'] == 0
        if 'device' in s:
            assert s['power_enable'] == s['reset_n'] == 'HIGH'
            assert s['errors'] == 0 and s['firmware'] == 'V1.6'
            boots.append((s['active'], s['build'], s['confirmed'], s['trial_count'], s['reason']))
            print('boot', identifiers[-1], boots[-1])
        if 'package_sha256' in s:
            n = s['pending_build']
            blob = (fw / f'build{n}.ota').read_bytes()
            assert hashlib.sha256(blob).hexdigest() == s['package_sha256']
            assert s['verified_sha256'] == s['payload_sha256'] == images[n]
            assert s['pending'] not in (s['active'], s['confirmed'])
            updates.append(n)
            print('install', n, s['bytes_per_second'], s['upgrade_seconds'])
        if s['reason'] == 6 and s['confirmed'] == s['active'] and not s['pending']:
            if s['build'] not in confirms:
                confirms.append(s['build'])
assert len(set(identifiers)) == len(identifiers) == 8
assert boots == [
    ('A', 1, 'A', 0, 0), ('B', 2, 'A', 1, 1), ('A', 3, 'B', 1, 1),
    ('B', 4, 'A', 1, 1), ('B', 4, 'A', 2, 1), ('A', 3, 'A', 0, 2),
    ('Recovery', 1, 'A', 0, 4), ('B', 4, 'A', 1, 1)]
assert updates == [2, 3, 4, 4] and confirms == [2, 3, 4]
print('PASS distinct Jetson boots, signed package hashes, trials, rollback and Recovery')

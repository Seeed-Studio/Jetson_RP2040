#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PICO_SDK_PATH="${PICO_SDK_PATH:-$(realpath ../J401-XOSC-AB/pico-sdk)}"
export SOURCE_DATE_EPOCH=1798170229
key=$(realpath "${1:?pass Ed25519 private PEM outside the tree}")
out=$(realpath -m "${2:-build-ota}")
mkdir -p "$out"
python3 - "$key" "$out" <<'PY'
from cryptography.hazmat.primitives import serialization as s
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pathlib import Path
import sys
key=s.load_pem_private_key(Path(sys.argv[1]).read_bytes(),None)
if not isinstance(key,Ed25519PrivateKey):raise ValueError('Ed25519 required')
raw=key.public_key().public_bytes(s.Encoding.Raw,s.PublicFormat.Raw)
(Path(sys.argv[2])/'ota_key.h').write_text("static const uint8_t ota_public_key[32]={"+",".join(map(str,raw))+"};\n")
PY
cmake -S . -B "$out" -DCMAKE_BUILD_TYPE=Release -DOTA_BUILD="${3:-5}"
cmake --build "$out" -j8
python3 tools/ota_package.py --key "$key" --out "$out" --build "${3:-5}"

#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gcc -std=c11 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all -no-pie -Iinc -Ivendor tests/host.c src/transfer.c vendor/sha256.c -o "$tmp/host"
"$tmp/host" > "$tmp/hash"
cat "$tmp/hash"
python3 -c 'import hashlib;print(hashlib.sha256(bytes(range(256))*2048).hexdigest())' | diff - "$tmp/hash"
echo "PASS 512KiB SHA-256, 32768 duplicates, 100000 frame mutations"

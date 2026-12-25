#!/bin/bash
# Compile the actual slot writer against a byte-array NOR model and a GPIO stub.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/hardware"
echo 'static inline bool gpio_get(unsigned pin) { return pin == 13; }' > "$tmp/hardware/gpio.h"
sed -n '/^#ifdef OTA_APP$/,$p' src/storage.c > "$tmp/writer.h"
gcc -std=c11 -Wall -Wextra -Werror -O1 -g -DOTA_APP -Iinc -I"$tmp" \
    -fno-sanitize-recover=all -fsanitize=address,undefined -no-pie \
    tests/slot_cut.c -o "$tmp/test"
"$tmp/test"

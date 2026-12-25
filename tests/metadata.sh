#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
gcc -std=c11 -O2 -Wall -Wextra -Werror -fno-sanitize-recover=all \
  -fsanitize=address,undefined -no-pie -Iinc tests/metadata.c src/metadata.c \
  -o "$tmp/metadata"
"$tmp/metadata"

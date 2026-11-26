#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy

set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
# shellcheck source=/dev/null
. "$ROOT/kaggle/lib.sh"

fail=0

expect_ok() {
    if ! validate_download "$1" 2>"$TMP/err"; then
        echo "FAIL: expected valid: $1: $(cat "$TMP/err")"
        fail=1
    fi
}

expect_bad() {
    if validate_download "$1" 2>"$TMP/err"; then
        echo "FAIL: expected invalid: $1"
        fail=1
    fi
}

head -c 2000 /dev/zero | tr '\0' 'a' > "$TMP/plain.bin"
expect_ok "$TMP/plain.bin"

printf '<!DOCTYPE html><html><title>Checking your browser</title></html>\n' > "$TMP/page.zst"
head -c 2000 /dev/zero | tr '\0' 'x' >> "$TMP/page.zst"
expect_bad "$TMP/page.zst"

printf 'not a zstd file but long enough ' > "$TMP/bad.zst"
head -c 2000 /dev/zero | tr '\0' 'x' >> "$TMP/bad.zst"
expect_bad "$TMP/bad.zst"

printf 'small' > "$TMP/small.bin"
expect_bad "$TMP/small.bin"

expect_bad "$TMP/missing.bin"

head -c 8192 /dev/urandom > "$TMP/data.txt"
if zstd -q -o "$TMP/data.zst" "$TMP/data.txt" 2>/dev/null; then
    expect_ok "$TMP/data.zst"
fi
if gzip -c "$TMP/data.txt" > "$TMP/data.gz" 2>/dev/null; then
    expect_ok "$TMP/data.gz"
fi

printf 'PAR1' > "$TMP/data.parquet"
head -c 2000 /dev/zero | tr '\0' 'q' >> "$TMP/data.parquet"
expect_ok "$TMP/data.parquet"

if [ "$fail" -ne 0 ]; then
    exit 1
fi
echo "validate_download: all cases passed"

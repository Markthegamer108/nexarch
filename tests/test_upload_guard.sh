#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy

set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/acq/fishtest" "$TMP/acq/master"
PAGE="$TMP/acq/fishtest/test_9999_positions.json.zst"
printf '<!DOCTYPE html><html><head><title>Checking your browser</title></head><body>Verifying you are not a bot</body></html>\n' > "$PAGE"
head -c 20000 /dev/zero | tr '\0' 'x' >> "$PAGE"

cat > "$TMP/kaggle" <<'EOF'
#!/bin/sh
echo "$*" >> "$CALLS"
exit 1
EOF
chmod +x "$TMP/kaggle"
export CALLS="$TMP/calls"
: > "$CALLS"

ACQUIRED_ROOT="$TMP/acq" KAGGLE_CLI="$TMP/kaggle" bash "$ROOT/kaggle/upload-all-to-kaggle.sh" > "$TMP/out" 2>&1 || {
    echo "upload script failed"; cat "$TMP/out"; exit 1
}

if [ -s "$CALLS" ]; then
    echo "FAIL: the kaggle CLI was called for an invalid file"
    cat "$CALLS"
    exit 1
fi
[ -f "$PAGE" ] || { echo "FAIL: invalid local file was deleted"; exit 1; }
LOG=$(ls "$TMP"/acq/master/verification_*.log)
grep -q 'INVALID:' "$LOG" || { echo "FAIL: no INVALID record"; cat "$LOG"; exit 1; }
[ ! -s "$TMP/acq/master/uploaded_datasets.txt" ] || { echo "FAIL: invalid file recorded as uploaded"; exit 1; }
echo "upload guard: invalid file was rejected, kept, and not uploaded"

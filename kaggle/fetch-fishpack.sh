#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Download the full fishpack32 binpack and verify its published size and
# SHA-256 before use. Requires about 36 GB of free disk.

set -euo pipefail
DEST=${1:-/kaggle/temp/fishpack32.bin}
URL=${FISHPACK_URL:-https://huggingface.co/datasets/mark43233/nexarch-binpacks/resolve/main/binpacks/fishpack32.bin}
BYTES=${FISHPACK_BYTES:-35576086528}
SHA=${FISHPACK_SHA256:-e7eed1a3295725b17e91ea6311f5687c588395f3b72f0f535c78abc5ea2ecdca}
TOK=${HF_TOKEN:-}
if [ -z "$TOK" ] && [ -f "$HOME/.cache/huggingface/token" ]; then
    TOK=$(cat "$HOME/.cache/huggingface/token")
fi

check() {
    local file=$1
    [ -f "$file" ] || return 1
    [ "$(stat -c%s "$file")" = "$BYTES" ] || return 1
    [ "$(sha256sum "$file" | cut -d' ' -f1)" = "$SHA" ]
}

if check "$DEST"; then
    echo "fishpack32 already verified: $DEST"
    exit 0
fi

DIR=$(dirname "$DEST")
mkdir -p "$DIR"
FREE_KB=$(df -Pk "$DIR" | awk 'NR==2 {print $4}')
NEED_KB=$((BYTES / 1024 + 2097152))
if [ "$FREE_KB" -lt "$NEED_KB" ]; then
    echo "fishpack32 needs $((NEED_KB / 1024 / 1024)) GiB free in $DIR, found $((FREE_KB / 1024 / 1024)) GiB"
    exit 1
fi

for attempt in 1 2 3 4 5; do
    echo "fishpack32 download attempt $attempt"
    rm -f "$DEST.part"
    if [ -n "$TOK" ]; then
        curl -fL --retry 3 --retry-delay 10 -C - -H "Authorization: Bearer $TOK" -o "$DEST.part" "$URL" || true
    else
        curl -fL --retry 3 --retry-delay 10 -C - -o "$DEST.part" "$URL" || true
    fi
    if check "$DEST.part"; then
        mv "$DEST.part" "$DEST"
        echo "fishpack32 verified: $DEST"
        exit 0
    fi
    echo "fishpack32 attempt $attempt failed verification"
    rm -f "$DEST.part"
    sleep 30
done

echo "fishpack32 could not be downloaded and verified"
exit 1

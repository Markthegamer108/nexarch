#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Download from verified sources only. No upload and no deletion happen here.
# Every file is size-checked and, when the source publishes one, SHA-256 checked.
#
# Selection is explicit so a typo cannot start a 400 GB download:
#   HF_REPO=owner/name HF_INCLUDE='glob1 glob2' HF_MAX_BYTES=... \
#     bash kaggle/acquire-all-data.sh
#   LICHESS_MONTHS='2024-01 2024-02' bash kaggle/acquire-all-data.sh
#
# See docs/data-sources.md for the verified list and licences.

set -euo pipefail
cd "$(dirname "$0")/.."

LOG="kaggle-out/acquire-$(date -u +%Y%m%d-%H%M%S).log"
mkdir -p kaggle-out
. kaggle/lib.sh

DEST=${ACQUIRE_DEST:-data/acquired/incoming}
mkdir -p "$DEST"
say "=== VERIFIED ACQUISITION ==="

if [ -z "${HF_REPO:-}" ] && [ -z "${LICHESS_MONTHS:-}" ]; then
    cat <<'EOF'
No source selected.

Verified sources (checked 2026-11-26, see docs/data-sources.md):
  HF_REPO=Lichess/fishnet-evals          CC0     Stockfish evals, one parquet per month
  HF_REPO=official-stockfish/fishtest_pgns LGPL-3.0 Fishtest PGN/JSON, 28k files
  HF_REPO=zhoudoe23/stockfish-fishtest-binpacks LGPL-3.0 21 Fishtest binpacks
  HF_REPO=linrock/test80-2024            see card T80 binpacks used for the current corpus
  HF_REPO=Lichess/chess-position-evaluations CC0  22 evaluation parquet shards
  HF_REPO=official-stockfish/master-binpacks ODbL-1.0 Stockfish binpacks
  LICHESS_MONTHS='2024-01'                CC0     database.lichess.org games

Examples:
  HF_REPO=Lichess/fishnet-evals HF_INCLUDE='standard_rated_2024_05.parquet' \
    HF_MAX_BYTES=20000000000 bash kaggle/acquire-all-data.sh
  LICHESS_MONTHS='2024-01' bash kaggle/acquire-all-data.sh

fishpack32 is not downloaded by default because it needs about 36 GB of disk.
Use kaggle/fetch-fishpack.sh on a machine with enough free space.
EOF
    exit 0
fi

if [ -n "${HF_REPO:-}" ]; then
    ARGS=(.venv/bin/python tools/hf_download.py "$HF_REPO" --dest "$DEST")
    for inc in ${HF_INCLUDE:-}; do
        ARGS+=(--include "$inc")
    done
    [ "${HF_MAX_FILES:-0}" -gt 0 ] && ARGS+=(--max-files "$HF_MAX_FILES")
    [ "${HF_MAX_BYTES:-0}" -gt 0 ] && ARGS+=(--max-bytes "$HF_MAX_BYTES")
    [ -n "${HF_LICENSE:-}" ] && ARGS+=(--license "$HF_LICENSE")
    say "HF repo: $HF_REPO includes: ${HF_INCLUDE:-*}"
    "${ARGS[@]}" >> "$LOG" 2>&1 || { say "HF download failed"; exit 1; }
    say "HF download complete: $DEST"
fi

if [ -n "${LICHESS_MONTHS:-}" ]; then
    for month in $LICHESS_MONTHS; do
        base="lichess_db_standard_rated_${month}.pgn.zst"
        dest="$DEST/$base"
        url="https://database.lichess.org/standard/$base"
        if [ -f "$dest" ] && validate_download "$dest"; then
            say "skip $base (verified)"
            continue
        fi
        say "download $url"
        rm -f "$dest.part"
        curl -fL -C - --retry 5 --retry-delay 15 -o "$dest.part" "$url" >> "$LOG" 2>&1 || {
            say "download failed: $url"
            exit 1
        }
        if ! validate_download "$dest.part"; then
            say "invalid payload: $url"
            rm -f "$dest.part"
            exit 1
        fi
        mv "$dest.part" "$dest"
        sha256sum "$dest" > "$dest.sha256"
        say "saved $dest ($(du -h "$dest" | cut -f1))"
    done
fi

say "=== ACQUISITION COMPLETE ==="
say "Files: $(find "$DEST" -type f | wc -l), size: $(du -sh "$DEST" | cut -f1)"

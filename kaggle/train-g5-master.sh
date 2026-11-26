#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Master training script for all mounted data sources.
# Discovers Nexarch-format position files under /kaggle/input, or reads a
# newline-separated list of paths/globs from G5_DATA_LIST.

set -euo pipefail
cd "$(dirname "$0")/.."

NAME=${1:-master-train}
CPUS=${2:-40}
OUT=${G5_OUT:-/kaggle/working/$NAME}
mkdir -p "$OUT"
PY=${PYTHON:-python}

HIDDEN=${G5_HIDDEN:-1024}
EPOCHS=${G5_EPOCHS:-10}
BUDGET=${G5_BUDGET:-600}
LR=${G5_LR:-0.00025}
BATCH=${G5_BATCH:-8192}
STREAM=${G5_STREAM:-16000000}
WDL=${G5_WDL:-0.4}
OUT_NAME=${G5_OUT_NAME:-nexarch-master}
INPUT=${G5_INPUT:-/kaggle/input}

echo "=== MASTER TRAIN: $NAME ==="
echo "CPUs: $CPUS"

mapfile -t ALL_FILES < <("$PY" - "$INPUT" "$OUT" <<'PY'
import glob
import os
import sys

root, out = sys.argv[1], sys.argv[2]
patterns = [
    "**/graded-g3-full.bin",
    "**/t80-*.bin",
    "**/lichess-*.bin",
    "**/fishnet-*.bin",
    "**/selfplay-*.bin",
    "**/fishpack*.bin",
    "**/data-*.bin",
]
override = os.environ.get("G5_DATA_LIST", "")
candidates = []
if override and os.path.exists(override):
    for line in open(override):
        line = line.strip()
        if line:
            candidates.extend(glob.glob(line, recursive=True))
else:
    for pattern in patterns:
        candidates.extend(glob.glob(os.path.join(root, pattern), recursive=True))
extra = os.environ.get("G5_EXTRA_DATA", "")
if extra:
    candidates.extend(glob.glob(extra, recursive=True))
seen = set()
for path in sorted(candidates):
    if path in seen or not os.path.isfile(path):
        continue
    size = os.path.getsize(path)
    if size < 32 or size % 32:
        continue
    if os.path.abspath(path).startswith(os.path.abspath(out) + os.sep):
        continue
    seen.add(path)
    print(path)
PY
)

if [ "${#ALL_FILES[@]}" -eq 0 ]; then
    echo "ERROR: no Nexarch-format .bin files found under $INPUT"
    exit 1
fi

TOTAL=0
for f in "${ALL_FILES[@]}"; do
    bytes=$(stat -c%s "$f")
    TOTAL=$((TOTAL + bytes / 32))
    echo "  $f ($((bytes / 1024 / 1024)) MiB)"
done
echo "Total files: ${#ALL_FILES[@]}, positions: $TOTAL"

RESUME=${G5_RESUME:-}
if [ -z "$RESUME" ] || [ ! -f "$RESUME" ]; then
    RESUME=$(find "$INPUT" -name 'nexarch-g4.pt' -print -quit)
fi
if [ -z "$RESUME" ] || [ ! -f "$RESUME" ]; then
    RESUME=$(find "$INPUT" -name '*.pt' ! -name '*.train.pt' -print -quit)
fi
[ -n "$RESUME" ] && [ -f "$RESUME" ] || { echo "ERROR: no .pt checkpoint under $INPUT"; exit 1; }
echo "Resuming from: $RESUME"
echo "Config: hidden=$HIDDEN epochs=$EPOCHS budget=${BUDGET}min lr=$LR batch=$BATCH stream=$STREAM wdl=$WDL"

"$PY" trainer/train.py \
    --data "${ALL_FILES[@]}" \
    --resume "$RESUME" \
    --hidden "$HIDDEN" \
    --epochs "$EPOCHS" \
    --time-budget "$BUDGET" \
    --batch "$BATCH" \
    --lr "$LR" \
    --stream "$STREAM" \
    --wdl "$WDL" \
    --out "$OUT/$OUT_NAME.nnue" \
    2>&1 | tee "$OUT/train.log"

[ -f "$OUT/$OUT_NAME.nnue" ] || { echo "ERROR: no output net produced"; exit 1; }
printf 'setoption name EvalFile value %s\nnnuecheck 100\n' "$OUT/$OUT_NAME.nnue" | ./engine/nexarch | tail -1 | tee -a "$OUT/train.log"
if ! grep -q 'all match' "$OUT/train.log"; then
    echo "ERROR: nnuecheck did not report all match"
    exit 1
fi
cp "$OUT/$OUT_NAME.nnue" "/kaggle/working/$OUT_NAME.nnue"
echo "Training complete: $OUT/$OUT_NAME.nnue"

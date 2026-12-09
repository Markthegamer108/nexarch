#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Weekly retrain on all accumulated data (supervised + curated self-play).
# Run every Saturday after the self-play fleet completes.

set -euo pipefail
cd "$(dirname "$0")/.."

WEEK=$(date -u +%Y-W%V)
NAME="nexarch-retrain-${WEEK}"
export LOG="kaggle-out/retrain-${WEEK}.log"
mkdir -p kaggle-out

. kaggle/lib.sh

say "=== Weekly Retrain $WEEK ==="

BUDGET=${RETRAIN_BUDGET:-600}
NEED=$(( BUDGET + 75 ))
REM_MIN=$(quota_minutes)
[ "${REM_MIN:-0}" -ge "$NEED" ] || {
    say "Insufficient GPU quota: ${REM_MIN:-0} min < ${NEED} min needed"
    exit 1
}

contains() {
    local needle=$1
    shift
    local item
    for item in "$@"; do
        [ "$item" = "$needle" ] && return 0
    done
    return 1
}

DATASETS=(
    markthegamer108/nexarch-ab-B-pt
    markthegamer108/nexarch-graded-g3
    markthegamer108/nexarch-t80-2024-01-jan
    markthegamer108/nexarch-t80-2024-02-feb
    markthegamer108/nexarch-t80-2024-03-mar
    markthegamer108/nexarch-lichess-evals
    markthegamer108/nexarch-fishnet-2025-01
    markthegamer108/nexarch-selfplay-2026-11-22
    markthegamer108/nexarch-selfplay-aws-2026-11-23
    markthegamer108/nexarch-selfplay-2026-11-24
)

while IFS= read -r ds; do
    [ -n "$ds" ] || continue
    if ! contains "$ds" "${DATASETS[@]}"; then
        DATASETS+=("$ds")
        say "Adding new self-play dataset: $ds"
    fi
done < <(.venv/bin/kaggle datasets list -m 2>/dev/null | awk '$1 ~ /^markthegamer108\/nexarch-selfplay-/ {print $1}')

DS_ARGS=()
for ds in "${DATASETS[@]}"; do
    if .venv/bin/kaggle datasets status "$ds" >/dev/null 2>&1; then
        DS_ARGS+=(--dataset "$ds")
    else
        say "Skipping missing dataset: $ds"
    fi
done
[ "${#DS_ARGS[@]}" -gt 0 ] || { say "No datasets available"; exit 1; }

if .venv/bin/kaggle datasets status markthegamer108/nexarch-latest-net >/dev/null 2>&1; then
    DS_ARGS+=(--dataset markthegamer108/nexarch-latest-net)
fi

HIDDEN=${RETRAIN_HIDDEN:-1024}
EPOCHS=${RETRAIN_EPOCHS:-10}
LR=${RETRAIN_LR:-0.00025}
BATCH=${RETRAIN_BATCH:-8192}
STREAM=${RETRAIN_STREAM:-16000000}

say "Config: hidden=$HIDDEN epochs=$EPOCHS budget=${BUDGET}min lr=$LR batch=$BATCH"

push_kernel "$NAME" 40 .venv/bin/python kaggle/job.py --name "$NAME" --gpu \
    --source markthegamer108/nexarch-confirm-g4 \
    "${DS_ARGS[@]}" \
    --cmd "RESUME=\$(find /kaggle/input -name ab-B.pt -print -quit); [ -n \"\$RESUME\" ] || { echo 'ERROR: ab-B.pt warm start not mounted'; exit 1; }; G5_RESUME=\$RESUME G5_HIDDEN=$HIDDEN G5_EPOCHS=$EPOCHS G5_BUDGET=$BUDGET G5_LR=$LR G5_BATCH=$BATCH G5_STREAM=$STREAM G5_OUT_NAME=g5-weekly bash kaggle/train-g5-master.sh {out} {cpus}" \
    --push || { say "Failed to launch $NAME"; exit 1; }

bash kaggle/ensure-kernel.sh "$NAME"

OUT_NNUE=$(find "kaggle-out/$NAME" -name 'g5-weekly.nnue' -print -quit 2>/dev/null)
if [ -z "$OUT_NNUE" ]; then
    OUT_NNUE=$(find "kaggle-out/$NAME" -name 'nexarch-master.nnue' -print -quit 2>/dev/null)
fi
if [ -n "$OUT_NNUE" ]; then
    say "New net: $OUT_NNUE"
    LATEST_DIR=$(mktemp -d)
    cp "$OUT_NNUE" "$LATEST_DIR/nexarch.nnue"
    for sidecar in "${OUT_NNUE%.nnue}.pt" "${OUT_NNUE%.nnue}.train.pt"; do
        [ -f "$sidecar" ] && cp "$sidecar" "$LATEST_DIR/"
    done
    cat > "$LATEST_DIR/dataset-metadata.json" <<EOF
{"title":"nexarch-latest-net","id":"markthegamer108/nexarch-latest-net","licenses":[{"name":"MIT"}],"description":"Latest weekly self-play net trained by Nexarch on accumulated supervised and self-play data. Source and licences: https://github.com/Markthegamer108/nexarch"}
EOF
    cp LICENSE "$LATEST_DIR/LICENSE"
    .venv/bin/kaggle datasets create -p "$LATEST_DIR" --public 2>&1 | tail -3 || \
        .venv/bin/kaggle datasets version -p "$LATEST_DIR" -m "Weekly retrain $WEEK" 2>&1 | tail -3
    say "Published as markthegamer108/nexarch-latest-net"

    cp "$OUT_NNUE" "nets/nexarch-g5-${WEEK}.nnue"
    say "Local copy: nets/nexarch-g5-${WEEK}.nnue"
else
    say "WARNING: No output net found in kaggle-out/$NAME/"
fi

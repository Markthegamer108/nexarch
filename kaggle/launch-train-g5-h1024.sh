#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Launch the Gen 5 h1024 training on Kaggle GPU.
# Trains on the 2.04B-position corpus. fishpack32 is audited NO-GO as a training
# binpack (degenerate result field); G5_FISHPACK=1 is retained only for legacy
# comparisons and must not be used for a promotion run.
# Warm start is pinned to Gen 5 ab-B, never the first .pt Kaggle happens to mount.

set -euo pipefail
cd "$(dirname "$0")/.."

NAME=${G5_H1024_NAME:-nexarch-train-g5-h1024}
export LOG=kaggle-out/launch-$NAME.log
mkdir -p kaggle-out
. kaggle/lib.sh
BUDGET=${G5_H1024_BUDGET:-720}
EPOCHS=${G5_H1024_EPOCHS:-8}
FISHPACK=${G5_FISHPACK:-0}
ONLY=${G5_ONLY:-g5-a}
B_LR=${G5_B_LR:-0.0004}
ST=$(kernel_state "$NAME" || true)
if [ -n "$ST" ]; then
  say "$NAME already exists ($ST): watching it instead of pushing again"
else
  REM_MIN=$(quota_minutes)
  NEED=$(( BUDGET + 15 + 60 ))
  [ "${REM_MIN:-0}" -ge "$NEED" ] || {
    say "$NAME: needs ${NEED} min (${BUDGET} training, 15 checkpoint, 60 reserve), quota has ${REM_MIN:-0} min"
    exit 1
  }
  say "$NAME: quota check ${REM_MIN} min left, ${NEED} min required"
  CMD=$(cat <<EOF
RESUME=\$(find /kaggle/input -name ab-B.pt -print -quit)
[ -n "\$RESUME" ] || { echo "ERROR: ab-B.pt warm start not mounted"; exit 1; }
export G5_RESUME="\$RESUME"
if [ "$FISHPACK" = 1 ]; then bash kaggle/fetch-fishpack.sh /kaggle/temp/fishpack32.bin || exit 1; export G5_EXTRA_DATA=/kaggle/temp/fishpack32.bin; fi
G5_MODE=h1024 G5_BUDGET=$BUDGET G5_EPOCHS=$EPOCHS G5_ONLY=$ONLY G5_A_LR=0.0002 G5_B_LR=$B_LR bash kaggle/train-g5.sh {out} {cpus}
EOF
)
  push_kernel "$NAME" 40 .venv/bin/python kaggle/job.py --name "$NAME" --gpu \
    --dataset markthegamer108/nexarch-ab-B-pt \
    --dataset markthegamer108/nexarch-g4-checkpoint \
    --dataset markthegamer108/nexarch-graded-g3 \
    --dataset markthegamer108/nexarch-t80-2024-01-jan \
    --dataset markthegamer108/nexarch-t80-2024-02-feb \
    --dataset markthegamer108/nexarch-t80-2024-03-mar \
    --dataset markthegamer108/nexarch-lichess-evals \
    --dataset markthegamer108/nexarch-fishnet-2025-01 \
    --dataset markthegamer108/nexarch-selfplay-2026-11-22 \
    --dataset markthegamer108/nexarch-selfplay-aws-2026-11-23 \
    --dataset markthegamer108/nexarch-selfplay-2026-11-24 \
    --cmd "$CMD" \
    --push || { say "could not launch $NAME"; exit 1; }
fi
bash kaggle/ensure-kernel.sh "$NAME"
say "$NAME finished"
say "candidates: $(find "kaggle-out/$NAME" -maxdepth 1 -name 'g5-[ab].nnue' -printf '%f ' 2>/dev/null)"

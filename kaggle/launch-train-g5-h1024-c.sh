#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Launch Gen 5 h1024 arm C on Kaggle: ab-B.pt warm start, configurable LR/epochs.
# Internally reuses the h1024 "g5-b" arm slot (GPU 1, 1024 hidden) but under its
# own kernel name, so its outputs land in kaggle-out/nexarch-train-g5-h1024-c-out.
# Env: G5_C_LR (default 0.0003), G5_C_BUDGET (default 580), G5_C_EPOCHS (default 5).

set -euo pipefail
cd "$(dirname "$0")/.."

NAME=${G5_C_NAME:-nexarch-train-g5-h1024-c}
export LOG=kaggle-out/launch-$NAME.log
mkdir -p kaggle-out
. kaggle/lib.sh
BUDGET=${G5_C_BUDGET:-580}
EPOCHS=${G5_C_EPOCHS:-5}
LR=${G5_C_LR:-0.0003}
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
  say "$NAME: quota check ${REM_MIN} min left, ${NEED} min required; arm C: LR=$LR budget=$BUDGET epochs=$EPOCHS"
  CMD=$(cat <<EOF
RESUME=\$(find /kaggle/input -name ab-B.pt -print -quit)
[ -n "\$RESUME" ] || { echo "ERROR: ab-B.pt warm start not mounted"; exit 1; }
export G5_RESUME="\$RESUME"
G5_MODE=h1024 G5_BUDGET=$BUDGET G5_EPOCHS=$EPOCHS G5_ONLY=g5-b G5_B_LR=$LR bash kaggle/train-g5.sh {out} {cpus}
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

#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Launch the Gen 5 full-data continuation from the h2048 checkpoint.
# fishpack32 is optional (G5_FISHPACK=1) because it needs about 36 GB of disk.

set -euo pipefail
cd "$(dirname "$0")/.."

NAME=${G5_FULL_NAME:-nexarch-train-g5-full-a}
export LOG=kaggle-out/launch-$NAME.log
mkdir -p kaggle-out
. kaggle/lib.sh
BUDGET=${G5_FULL_BUDGET:-600}
FISHPACK=${G5_FISHPACK:-0}
D=kaggle-out/nexarch-train-g5-a
if [ ! -f "$D/collected/remote-status" ]; then
  say "$NAME: the h2048 run is not complete yet"
  exit 1
fi
S=$(cat "$D/collected/remote-status")
{ [ "$S" = COMPLETE ] || [ "$S" = COMPLETE_PARTIAL ]; } || {
  say "$NAME: the h2048 run ended as $S"
  exit 1
}
ST=$(kernel_state "$NAME")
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
R=\$(find /kaggle/input -name g5-a.pt -print -quit); test -n "\$R" || exit 1
if [ "$FISHPACK" = 1 ]; then bash kaggle/fetch-fishpack.sh /kaggle/temp/fishpack32.bin || exit 1; export G5_EXTRA_DATA=/kaggle/temp/fishpack32.bin; fi
G5_BUDGET=$BUDGET G5_EPOCHS=8 G5_ONLY=g5-a G5_RESUME="\$R" G5_A_LR=0.0003 bash kaggle/train-g5.sh {out} {cpus}
EOF
)
  push_kernel "$NAME" 40 .venv/bin/python kaggle/job.py --name "$NAME" --gpu --internet \
    --source markthegamer108/nexarch-train-g5-a \
    --dataset markthegamer108/nexarch-graded-g3 \
    --dataset markthegamer108/nexarch-t80-2024-01-jan \
    --dataset markthegamer108/nexarch-t80-2024-02-feb \
    --dataset markthegamer108/nexarch-t80-2024-03-mar \
    --dataset markthegamer108/nexarch-lichess-evals \
    --dataset markthegamer108/nexarch-fishnet-2025-01 \
    --dataset markthegamer108/nexarch-selfplay-2026-11-22 \
    --dataset markthegamer108/nexarch-g5-starts \
    --cmd "$CMD" \
    --push || { say "could not launch $NAME"; exit 1; }
fi
bash kaggle/ensure-kernel.sh "$NAME"
say "$NAME finished: $(head -1 kaggle-out/$NAME.done 2>/dev/null)"
say "candidates: $(find "kaggle-out/$NAME" -maxdepth 1 -name 'g5-[ab].nnue' -printf '%f ' 2>/dev/null)"

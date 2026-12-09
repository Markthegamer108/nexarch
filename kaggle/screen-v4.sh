#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Turn a finished nexarch-train-v4-ab run into a verdict.
#   bash kaggle/screen-v4.sh kaggle-out/nexarch-train-v4-ab/collected
#
# The A/B collects four things we care about:
#   v4-a.nnue  arm A = Gen 5 warm start, NO branch      (v1 format, further-trained control)
#   v4-b.nnue  arm B = Gen 5 warm start + threats block (v4 format)
#   v4-b.pt    arm B checkpoint (for net_diff on the branch rows)
#
# Screens, cheapest first:
#   1. net_diff  B vs A   -> is the branch alive at all (nonzero eval divergence)?
#   2. net_diff  B vs g5  -> how far the branch moved the deployed net's eval
#   3. match     B vs A   -> does the branch help on the same recipe?          (the experiment)
#   4. match     B vs g5  -> does it beat the deployed net?                    (promotion gate)
#   5. match     A vs g5  -> did extra training alone help the control?        (context for 3)
#
# Fixed-node games, so a busy CPU makes this slower but never changes the result or risks a forfeit.
# Exit: 0 all screens ran, 1 a screen failed or a net is missing.
set -euo pipefail
DIR=${1:?usage: $0 <collected-dir>}
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
ENG=./engine/trident
G5=nets/trident-g5.nnue
G5PT=../trident-nnue/build-nets/archive/g5ab-2026-12-03/ab-B.pt
BOOK=openings/uho-8mvs.epd
NODES=${SCREEN_NODES:-20000}
GAMES=${SCREEN_GAMES:-60}
CONC=${SCREEN_CONC:-3}
SEED=${SCREEN_SEED:-20261206}

A=$DIR/v4-a.nnue
B=$DIR/v4-b.nnue
BPT=$DIR/v4-b.pt
APT=$DIR/v4-a.pt
OUT=$DIR/screen
mkdir -p "$OUT"

for f in "$A" "$B"; do [ -s "$f" ] || { echo "MISSING $f"; exit 1; }; done

echo "== formats"
for n in "$A" "$B" "$G5"; do
  printf 'uci\nsetoption name EvalFile value %s\nisready\nquit\n' "$n" \
    | "$ENG" 2>&1 | grep -E 'loaded network' | sed 's/^info string //'
done

echo "== nnuecheck (incremental == full refresh)"
for n in "$A" "$B"; do
  r=$(printf 'setoption name EvalFile value %s\nnnuecheck 100\nquit\n' "$n" \
        | "$ENG" 2>/dev/null | grep -E 'nnuecheck:' | tail -1)
  echo "$n: $r"
  grep -q 'all match' <<<"$r" || { echo "FAILED nnuecheck on $n"; exit 1; }
done

netdiff() {  # label a_pt b_pt
  echo "== net_diff $1 ($2 vs $3)"
  "$PY" tools/net_diff.py --a "$2" --b "$3" --count 300 2>&1 | tail -12 | tee "$OUT/netdiff-$1.txt"
}
if [ -s "$BPT" ] && [ -s "$APT" ]; then netdiff b-vs-a "$BPT" "$APT"; else echo "(skip b-vs-a net_diff: no .pt pair)"; fi
netdiff b-vs-g5 "$BPT" "$G5PT"

match() {  # label a-net b-net
  local label=$1 anet=$2 bnet=$3
  echo "== match $label: $anet vs $bnet, $GAMES games, $NODES nodes"
  "$PY" tools/match.py --a "$ENG" --a-opt "EvalFile=$anet" --a-opt Gambits=false \
    --b "$ENG" --b-opt "EvalFile=$bnet" --b-opt Gambits=false \
    --games "$GAMES" --nodes "$NODES" --concurrency "$CONC" --book "$BOOK" \
    --seed "$SEED" 2>&1 | tail -20 | tee "$OUT/match-$label.txt"
}

match b-vs-a "$B" "$A"
match b-vs-g5 "$B" "$G5"
match a-vs-g5 "$A" "$G5"

echo "== summary"
grep -hE 'Elo|pentanomial|games' "$OUT"/match-*.txt 2>/dev/null | sed 's/^/  /'
echo "screens written to $OUT"

#!/bin/bash
# G2 corpus passes: every corpus source against the pilot group table (g2_corpus.py).
#   Phase A: local sources. T80 Jan/Feb/Mar 2024 are regenerated exactly as kaggle/prepare-t80.sh produced
#            them (same converter, every=10/5/5, filter=1; counts must equal the corpus logs), plus the local
#            self-play and graded g3 files, and the two small self-play sets the h1024 launcher also attaches.
#   Phase B: the downloaded Kaggle archives (fishnet 2025-01, Lichess evaluations), read in place from ZIP.
# Memory (MemAvailable) and free disk are logged every 5 s to memlog-<phase>.txt.
set -euo pipefail
cd "$(dirname "$0")/../.."
PHASE=${1:?phase A or B}
W=$HOME/.cache/nexarch-mb-pilot/g2
C=$W/corpus
Z=$HOME/.cache/nexarch-mb-pilot/corpus
T=$HOME/.cache/nexarch-binpack/t80
CONV=$HOME/.cache/nexarch-binpack/build/binpack2nexarch
PY=.venv/bin/python
M=(experiments/mb-pilot/g2_corpus.py --u "$W/U" --sample "$W/sample.npz")
mkdir -p "$C"
( while :; do echo "$(date +%s) $(awk '/MemAvailable/ {print $2}' /proc/meminfo) $(df -B1M --output=avail / | tail -1 | tr -dc 0-9)"; sleep 5; done ) > "$C/memlog-$PHASE.txt" &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null || true' EXIT
start=$(date +%s)
pids=()
if [ "$PHASE" = A ]; then
  for f in data/selfplay-2026-11-22.bin data/graded-g3-full.bin data/aws-raw/selfplay-aws-2026-11-23.bin data/data-g4a-2026-11-24.bin; do
    echo "identity $f: $(stat -c '%s bytes, inode %i, links %h' "$f"); same inode: $(find "$HOME/.cache/nexarch-kds" -samefile "$f" 2>/dev/null | tr '\n' ' ')" >> "$C/identity.txt"
  done
  "$CONV" "$T/jan-full.binpack" /dev/stdout every=10 2> "$C/t80-jan.conv.log" \
    | $PY -I "${M[@]}" --label t80-2024-01 --expect 236453680 --out "$C/t80-jan" --stdin & pids+=($!)
  zstd -dc "$T/test80-2024-02-feb-2tb7p.min-v2.v6.binpack.zst" | "$CONV" /dev/stdin /dev/stdout every=5 2> "$C/t80-feb.conv.log" \
    | $PY -I "${M[@]}" --label t80-2024-02 --expect 425309969 --out "$C/t80-feb" --stdin & pids+=($!)
  zstd -dc "$T/test80-2024-03-mar-2tb7p.min-v2.v6.binpack.zst" | "$CONV" /dev/stdin /dev/stdout every=5 2> "$C/t80-mar.conv.log" \
    | $PY -I "${M[@]}" --label t80-2024-03 --expect 538931679 --out "$C/t80-mar" --stdin & pids+=($!)
  (
    $PY -I "${M[@]}" --label selfplay-2026-11-22 --expect 83101759 --out "$C/selfplay-1122" --files data/selfplay-2026-11-22.bin
    $PY -I "${M[@]}" --label graded-g3 --expect 33516621 --out "$C/graded-g3" --files data/graded-g3-full.bin
    $PY -I "${M[@]}" --label selfplay-aws-2026-11-23 --expect 1189526 --out "$C/selfplay-aws" --files data/aws-raw/selfplay-aws-2026-11-23.bin
    $PY -I "${M[@]}" --label selfplay-2026-11-24 --expect 605640 --out "$C/selfplay-1124" --files data/data-g4a-2026-11-24.bin
  ) & pids+=($!)
  :
else
  # B = both archives; Bf / Bl = fishnet / Lichess alone (used when one archive is ready before the other)
  if [ "$PHASE" = B ] || [ "$PHASE" = Bf ]; then
    $PY -I "${M[@]}" --label fishnet-2025-01 --expect 435613130 --out "$C/fishnet" --zip "$Z/nexarch-fishnet-2025-01.zip" & pids+=($!)
  fi
  if [ "$PHASE" = B ] || [ "$PHASE" = Bl ]; then
    $PY -I "${M[@]}" --label lichess-evals --expect 289759105 --out "$C/lichess" --zip "$Z/nexarch-lichess-evals.zip" & pids+=($!)
  fi
  :
fi
rc=0
for p in "${pids[@]}"; do wait "$p" || rc=1; done
echo "phase $PHASE finished in $(( $(date +%s) - start )) s, rc=$rc"
exit $rc

#!/bin/bash
# T91 audit: exact fingerprint overlap of the T91 samples with the Gen 5 corpus sources that exist locally.
# T80 Jan/Feb/Mar 2024 are regenerated exactly as kaggle/prepare-t80.sh produced them (same converter,
# every=10/5/5, same filter) and streamed, so no converted file is written. Corpus counts to match:
# Jan 236,453,680, Feb 425,309,969, Mar 538,931,679 (kaggle-out/prepare-t80-*.log).
set -euo pipefail
cd "$(dirname "$0")/../.."
HERE=experiments/t91-audit
A=$HOME/.cache/nexarch-t91-audit
W=$A/work
T=$HOME/.cache/nexarch-binpack/t80
CONV=$HOME/.cache/nexarch-binpack/build/binpack2nexarch
PY=.venv/bin/python
FPS=$W/t91-fps.npy
$PY -I $HERE/make_fps.py "$FPS" "$W"/t91-0*.bin

t80() {  # month every save-every source
  local m=$1 every=$2 k=$3 src=$4
  if [ "${src##*.}" = zst ]; then
    zstd -dc "$src" | "$CONV" /dev/stdin /dev/stdout every="$every" 2> "$W/t80-$m.conv.log"
  else
    "$CONV" "$src" /dev/stdout every="$every" 2> "$W/t80-$m.conv.log"
  fi | $PY -I $HERE/fpstream.py --fps "$FPS" --summary "$W/ov-t80-$m.json" \
         --save-every "$k" --save "$W/t80-$m-corpus-sample.bin" --label "t80-$m"
}
t80 jan 10 800 "$T/jan-full.binpack" &
t80 feb 5 1400 "$T/test80-2024-02-feb-2tb7p.min-v2.v6.binpack.zst" &
t80 mar 5 1800 "$T/test80-2024-03-mar-2tb7p.min-v2.v6.binpack.zst" &
(
  for f in selfplay:data/selfplay-2026-11-22.bin graded-g3:data/graded-g3-full.bin \
           lichess-evals-partial:"data/lichess/lichess-data_0000.bin data/lichess/lichess-data_0001.bin data/lichess/lichess-data_0002.bin" \
           fishnet-2024-07-proxy:data/fishnet/fishnet-standard_rated_2024_07.bin; do
    name=${f%%:*}
    # shellcheck disable=SC2086
    cat ${f#*:} | $PY -I $HERE/fpstream.py --fps "$FPS" --summary "$W/ov-$name.json" --label "$name"
  done
  "$CONV" "$A/mar.binpack" /dev/stdout 2> "$W/t91-mar-full.conv.log" \
    | $PY -I $HERE/fpstream.py --fps "$FPS" --summary "$W/mult-t91-mar-full.json" --label t91-mar-full
) &
wait
for f in "$W"/t80-*.conv.log "$W"/t91-mar-full.conv.log; do echo "$(basename "$f"): $(tail -1 "$f")"; done
echo "overlap passes done"

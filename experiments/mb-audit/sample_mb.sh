#!/bin/bash
# official-stockfish/master-binpacks pre-acquisition audit: whole-file samples of all 13 binpacks without a
# full download. Each file: eight 4 MiB HTTP range requests at (2k+1)/16 of the file (k = 0..7), cut to
# complete binpack chunks with ../t91-audit/extract_chunks.py (all files use ~1 MiB chunks). Counts use
# every position of the cut chunks; the analysis sample takes every N-th position (~400k sampled per file).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
T91=$HERE/../t91-audit
A=$HOME/.cache/nexarch-mb-audit
R=$A/ranges
W=$A/work
mkdir -p "$R" "$W"
CONV=$HOME/.cache/nexarch-binpack/build/binpack2nexarch
REV=1e095a758c630bc58d0b6dac4da44fcd38ac89c2
BASE=https://huggingface.co/datasets/official-stockfish/master-binpacks/resolve/$REV
LEN=$((4 * 1024 * 1024))
curl -sSf -m 60 "https://huggingface.co/api/datasets/official-stockfish/master-binpacks/tree/$REV" > "$W/tree.json"
FILES=$(python3 -I -c 'import json,sys; [print(x["path"]) for x in json.load(open(sys.argv[1])) if x["path"].endswith(".binpack")]' "$W/tree.json")
for F in $FILES; do
  n=${F%.binpack}
  SIZE=$(python3 -I -c 'import json,sys; print([x["size"] for x in json.load(open(sys.argv[1])) if x["path"] == sys.argv[2]][0])' "$W/tree.json" "$F")
  : > "$R/$n.binpack"
  for k in 0 1 2 3 4 5 6 7; do
    OFF=$((SIZE * (2 * k + 1) / 16))
    P=$R/$n-r$k.part
    [ -s "$P" ] || curl -sSfL -m 300 -r "$OFF-$((OFF + LEN - 1))" -o "$P" "$BASE/$F"
    echo "$n r$k size $SIZE offset $OFF: $(python3 -I "$T91/extract_chunks.py" "$P" "$P.chunks")"
    cat "$P.chunks" >> "$R/$n.binpack"
  done
  C=$("$CONV" "$R/$n.binpack" /dev/null 2>&1 | tail -1)
  echo "$n counts: $C | chunk bytes $(stat -c %s "$R/$n.binpack")"
  READ=$(echo "$C" | sed -E 's/.*: ([0-9]+) positions read.*/\1/')
  EVERY=$(( READ / 400000 > 1 ? READ / 400000 : 1 ))
  echo "$n sample every=$EVERY: $("$CONV" "$R/$n.binpack" "$W/mb-$n.bin" every="$EVERY" 2>&1 | tail -1)"
done

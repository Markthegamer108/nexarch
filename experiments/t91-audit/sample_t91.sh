#!/bin/bash
# T91 pre-acquisition audit: representative samples of all five months without a full download.
# Jan/Feb/Apr/May: four 6 MiB HTTP range requests per file (at 1/8, 3/8, 5/8, 7/8 of the file), cut to
# complete binpack chunks. Mar: the same ranges cut from the local, MD5-verified full file (this checks
# the range method against the exact full-file counts), plus every 1000th position of the whole file.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
A=$HOME/.cache/nexarch-t91-audit
R=$A/ranges
W=$A/work
mkdir -p "$R" "$W"
CONV=$HOME/.cache/nexarch-binpack/build/binpack2nexarch
REV=71c0e79b934bd5f05e52119607e22a1c8d377bc4
BASE=https://huggingface.co/datasets/adamtwiss/t91-binpacks-filtered/resolve/$REV
LEN=$((6 * 1024 * 1024))
curl -sSf -m 60 "https://huggingface.co/api/datasets/adamtwiss/t91-binpacks-filtered/tree/$REV" > "$W/tree.json"
for m in 01-jan 02-feb 03-mar 04-apr 05-may; do
  F=test91-2026-$m-69gb6p.min-v2.v6.binpack
  SIZE=$(python3 -I -c 'import json,sys; print([x["size"] for x in json.load(open(sys.argv[1])) if x["path"] == sys.argv[2]][0])' "$W/tree.json" "$F")
  : > "$R/$m.binpack"
  for k in 1 3 5 7; do
    OFF=$((SIZE * k / 8))
    P=$R/$m-r$k.part
    if [ "$m" = 03-mar ]; then
      dd if="$A/mar.binpack" of="$P" bs=1M iflag=skip_bytes,count_bytes skip="$OFF" count="$LEN" status=none
    else
      [ -s "$P" ] || curl -sSfL -m 300 -r "$OFF-$((OFF + LEN - 1))" -o "$P" "$BASE/$F"
    fi
    echo "$m r$k size $SIZE offset $OFF: $(python3 -I "$HERE/extract_chunks.py" "$P" "$P.chunks")"
    cat "$P.chunks" >> "$R/$m.binpack"
  done
  echo "$m counts: $("$CONV" "$R/$m.binpack" /dev/null 2>&1 | tail -1) | chunk bytes $(stat -c %s "$R/$m.binpack")"
  echo "$m sample: $("$CONV" "$R/$m.binpack" "$W/t91-$m-range.bin" every=10 2>&1 | tail -1)"
done
echo "mar spread: $("$CONV" "$A/mar.binpack" "$W/t91-03-mar-spread.bin" every=1000 2>&1 | tail -1)"

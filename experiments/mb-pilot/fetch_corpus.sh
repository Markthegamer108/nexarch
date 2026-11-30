#!/bin/bash
# G2 corpus acquisition: the two corpus parts that are not local (fishnet 2025-01, Lichess evaluations), as
# the ZIP archives Kaggle serves. They are never extracted; g2_corpus.py reads the members in place.
# The Kaggle CLI resumes a partial download only when its .kaggle-partial marker matches the server's ETag and
# size (Range + If-Range), so killed attempts are resumed safely. Each attempt is bounded and the disk is
# checked before every attempt.
set -uo pipefail
cd "$(dirname "$0")/../.."
D=$HOME/.cache/nexarch-mb-pilot/corpus
LOG=$D/fetch.log
MIN_FREE_GB=15
mkdir -p "$D"

fetch() {  # dataset
  local ds=$1 zip=$D/$1.zip
  for attempt in 1 2 3 4 5 6 7 8; do
    local free have
    free=$(df -B1G --output=avail "$D" | tail -1 | tr -dc 0-9)
    have=$(stat -c %s "$zip" 2>/dev/null || echo 0)
    echo "$(date -u +%FT%TZ) $ds attempt $attempt: local $have bytes, ${free} GB free" >> "$LOG"
    if [ "$free" -lt "$MIN_FREE_GB" ]; then
      echo "$(date -u +%FT%TZ) $ds: STOP, free disk below ${MIN_FREE_GB} GB" >> "$LOG"
      return 2
    fi
    if [ "$have" -gt 0 ] && [ ! -e "$zip.kaggle-partial" ]; then
      echo "$(date -u +%FT%TZ) $ds: complete ($have bytes)" >> "$LOG"
      return 0
    fi
    timeout 600 .venv/bin/kaggle datasets download -d "markthegamer108/$ds" -p "$D" -q >> "$LOG" 2>&1 &
    local pid=$!
    sleep 5
    [ -e "$zip.kaggle-partial" ] && echo "$(date -u +%FT%TZ) $ds resume marker: $(cat "$zip.kaggle-partial")" >> "$LOG"
    wait "$pid"
    echo "$(date -u +%FT%TZ) $ds attempt $attempt exit $? size $(stat -c %s "$zip" 2>/dev/null || echo 0)" >> "$LOG"
  done
  echo "$(date -u +%FT%TZ) $ds: FAILED after 8 attempts" >> "$LOG"
  return 1
}

fetch nexarch-fishnet-2025-01 && fetch nexarch-lichess-evals
echo "$(date -u +%FT%TZ) fetch finished rc=$? free $(df -h --output=avail "$D" | tail -1)" >> "$LOG"

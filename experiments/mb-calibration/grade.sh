#!/bin/bash
# SF19 calibration of the three proposed master-binpacks files.
# Configuration: Stockfish 19, 20,000 nodes, 1 thread, 16 MB hash per worker, 6 workers, tools/grade.py.
# Input: the fixed 10,000-position samples from select_samples.py (seed 20261129).
set -euo pipefail
cd "$(dirname "$0")/../.."
OUT=experiments/mb-calibration
for f in wrongIsRight_nodes5000pv2 data_pv-2_diff-100_nodes-5000 nodes5000pv2_UHO; do
  echo "=== $f $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  .venv/bin/python tools/grade.py \
    --config "$OUT/referee-sf19.json" \
    --data "$OUT/calib-$f.bin" \
    --out "$OUT/calib-$f.sf19" \
    --nodes 20000 --workers 6 --seconds 3600 2>&1 | tee "$OUT/grade-$f.log"
done

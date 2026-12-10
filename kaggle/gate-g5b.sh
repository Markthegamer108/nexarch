#!/usr/bin/env bash
# Gate arm B (g5-b): copy candidate net, verify it loads, run Stage-1 fixed-node
# screen; on PASS auto-launch Stage-2 SPRT in the background.
# Usage: bash kaggle/gate-g5b.sh
cd /home/mark/projects/trident || exit 1
LOG=kaggle-out/gate-g5b.log
say() { echo "$(TZ=Europe/Berlin date '+%F %H:%M:%S') $*" | tee -a "$LOG"; }

NAME="g5-b-abb-20261210"
SRC=$(find kaggle-out/nexarch-train-g5-h1024-b-out -name 'g5-b.nnue' 2>/dev/null | head -1)
[ -n "$SRC" ] || { say "ERROR: g5-b.nnue not found under kaggle-out/nexarch-train-g5-h1024-b-out (did the watcher pull outputs?)"; exit 1; }

cp -f "$SRC" "nets/$NAME.nnue"
PT=$(find kaggle-out/nexarch-train-g5-h1024-b-out -name 'g5-b*.pt' 2>/dev/null | head -1)
[ -n "$PT" ] && cp -f "$PT" "nets/$NAME.pt"
say "candidate: nets/$NAME.nnue $(sha256sum "nets/$NAME.nnue" | cut -c1-16)… $(stat -c%s "nets/$NAME.nnue") bytes"
[ -n "$PT" ] && say "checkpoint: nets/$NAME.pt"

# verify: net loads, engine reports Trident 5, UCI_Chess960 present
V=$( { echo uci; sleep 1; printf 'setoption name EvalFile value nets/%s.nnue\n' "$NAME"; sleep 2; echo quit; } | timeout 20 ./engine/trident 2>&1 )
N=$(grep -m1 '^id name' <<<"$V" | awk '{print $3, $4}')
O960=$(grep -c 'UCI_Chess960' <<<"$V")
say "verify: name='$N' UCI_Chess960_lines=$O960"
case "$N" in *"Trident 5"*) ;; *) say "ERROR: net did not load as Trident 5"; exit 1;; esac
[ "${O960:-0}" -ge 1 ] || { say "ERROR: UCI_Chess960 option missing"; exit 1; }

# Stage 1: fixed-node screen (100k nodes, 300 pairs, UHO-8mvs, concurrency 6,
# per-side EvalFile + Gambits=false, Hash=16, Threads=1) — same protocol as g5-a
OUT=experiments/audit-queue/screen-g5b-abb-nodes
rm -f "$OUT/pairs.jsonl" "$OUT/games.pgn"
say "stage 1: screen start (seed 20261250)"
.venv/bin/python experiments/match-tools/limit_match.py \
  --base ./engine/trident --cand ./engine/trident \
  --net nets/trident-g5.nnue \
  --base-opt Gambits=false \
  --cand-opt Gambits=false --cand-opt "EvalFile=nets/$NAME.nnue" \
  --nodes 100000 --max-pairs 300 --concurrency 6 --seed 20261250 \
  --out "$OUT" >> "$LOG" 2>&1
say "stage 1: screen done"

SUM="$OUT/summary.json"
[ -f "$SUM" ] || { say "ERROR: no summary.json"; exit 1; }
R=$(.venv/bin/python - <<'PY'
import json
s = json.load(open("experiments/audit-queue/screen-g5b-abb-nodes/summary.json"))
print(f'elo {s["elo"]:+.1f}  95% [{s["elo_95"][0]:+.1f}, {s["elo_95"][1]:+.1f}]  penta [{ " ".join(map(str, s["pentanomial"])) }]')
PY
)
say "stage 1 result: $R"

PASS=0
.venv/bin/python - <<PY && PASS=1
import json, sys
s = json.load(open("$SUM"))
sys.exit(0 if (s["elo"] > 20 and s["elo_95"][0] > 0) else 1)
PY

if [ "$PASS" -eq 1 ]; then
  say "GATE PASS — launching stage 2 SPRT (10+0.1s, exact LLR [0,10], max 1500 pairs, concurrency 4)"
  nohup .venv/bin/python experiments/match-tools/sprt_match.py \
    --base ./engine/trident --cand ./engine/trident \
    --net nets/trident-g5.nnue \
    --base-opt Gambits=false \
    --cand-opt Gambits=false --cand-opt "EvalFile=nets/$NAME.nnue" \
    --tc 10+0.1 --elo0 0 --elo1 10 --llr exact \
    --max-pairs 1500 --concurrency 4 --seed 20261250 \
    --out experiments/audit-queue/sprt-g5b-abb >> kaggle-out/sprt-g5b.log 2>&1 &
  say "SPRT started (pid $!), log kaggle-out/sprt-g5b.log"
else
  say "GATE FAIL — arm B not promoted; record entry in experiments/audit-queue/README.md"
fi

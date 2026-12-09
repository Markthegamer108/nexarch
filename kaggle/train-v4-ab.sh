#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# NXNN v4 threat-branch A/B, inside one Kaggle session with two T4 GPUs.
#   arm A (GPU 0): Gen 5 warm start, NO branch      -> the control for this data and recipe
#   arm B (GPU 1): Gen 5 warm start, --block threats
# Both arms get identical flags and read the same 26-file corpus (2,042,685,943 positions); only `--block` and
# `--out` differ. The warm start is exact: at step 0 a v4 net evaluates exactly like Gen 5 (the branch's output
# columns are zero), so the A/B difference is what the branch learns, not a geometry or data change.
#
# Why a control arm: the pilot on the second Modal account trained on a 408M-position subset, so a v4 gain could
# be data drift. Arm A absorbs that drift; only (B - A) is the branch's contribution.
#
# Kaggle's 4 vCPUs are the real bottleneck for v4 (threat decoding is ~8.3 us/position single-threaded), so each
# arm decodes with 2 threads while the other 2 vCPUs serve the GPU: --decode-workers 2 --torch-threads 1.
#
# Exit: 0 both arms trained and checked, 1 an arm failed, 2 an input/environment check failed.
set -euo pipefail
mkdir -p "${1:?output dir}"
OUT=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
IN=/kaggle/input

STEPS=${V4_STEPS:-600000}
SNAPS=${V4_SNAPS:-150000,300000,450000}
SAVE=${V4_SAVE:-4000}
HARD_S=${V4_HARD_S:-37200}          # SIGTERM per arm (10 h 20 m) inside Kaggle's 12 h session
HIDDEN=1024 BATCH=8192 LR=0.0002 WDL=0.4
# A v4 position decodes to 640 bytes (32+32 piece features and 128+128 threat features, int16), so a chunk of N
# positions costs N*640 bytes and the prefetch window holds --decode-workers+1 of them. 2M keeps each arm under
# ~4 GB; 8M would be 15 GB per arm and two arms would not fit in Kaggle's RAM.
STREAM=${V4_STREAM:-2000000}
WORKERS=${V4_DECODE_WORKERS:-2}
TTHREADS=${V4_TORCH_THREADS:-1}

CORPUS_FILES=26
CORPUS_BYTES=65365950176
START_BYTES=3164445
START_SHA=74c70a9b1e77e6fadbc6d452d0619aaf6306b5f2debcd20f4bc0ba548cb2d6b3
if [ "${V4_SELFTEST:-0}" = 1 ]; then  # local CPU test of this script; the launcher never sets it
  IN=${V4_SELFTEST_INPUT:?set V4_SELFTEST_INPUT to a dir with one .bin and one small ab-B.pt}
  STEPS=${V4_STEPS:-600} SNAPS=${V4_SNAPS:-200} SAVE=${V4_SAVE:-100} HARD_S=${V4_HARD_S:-900}
  HIDDEN=16 BATCH=256 STREAM=65536 WORKERS=${V4_DECODE_WORKERS:-2} TTHREADS=1
  CORPUS_FILES=1 CORPUS_BYTES=0 START_BYTES=0 START_SHA=""
fi

T0=$(date +%s)
echo "== environment"
{
  date -u
  nproc
  grep -m1 'model name' /proc/cpuinfo
  free -g | head -2
  df -h "$OUT" | tail -1
  nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || true
  "$PY" -c 'import torch; print("torch", torch.__version__, "cuda", torch.cuda.is_available(), torch.cuda.device_count())'
} | tee "$OUT/environment.txt"

echo "== inputs: every corpus file must be one of the 26 pinned sizes, and ab-B.pt must be the pinned warm start"
mapfile -t CORPUS < <(find "$IN" -name '*.bin' -type f | sort)
START=$(find "$IN" -name 'ab-B.pt' -type f -print -quit)
if [ "${#CORPUS[@]}" -ne "$CORPUS_FILES" ]; then
  echo "input check FAILED: ${#CORPUS[@]} .bin files mounted, expected $CORPUS_FILES"
  ls -la "${CORPUS[@]}" 2>/dev/null | head -30
  exit 2
fi
[ -n "$START" ] || { echo "input check FAILED: ab-B.pt is not mounted"; exit 2; }
if ! "$PY" - "$OUT" "$START" "$START_BYTES" "$START_SHA" "$CORPUS_FILES" "$CORPUS_BYTES" "${CORPUS[@]}" <<'PY'; then
import hashlib, os, sys
out, start, want_bytes, want_sha, want_files, want_total, *corpus = sys.argv[1:]
want_bytes, want_files, want_total = int(want_bytes), int(want_files), int(want_total)
bad = []
if want_bytes and os.path.getsize(start) != want_bytes:
    bad.append(f"ab-B.pt is {os.path.getsize(start):,} bytes, expected {want_bytes:,}")
elif want_sha:
    got = hashlib.sha256(open(start, "rb").read()).hexdigest()
    if got != want_sha:
        bad.append(f"ab-B.pt sha256 {got}, expected {want_sha}")
sizes = []
for p in corpus:
    n = os.path.getsize(p)
    if n % 32:
        bad.append(f"{os.path.basename(p)}: {n:,} bytes is not a whole number of 32-byte records")
    sizes.append((n, os.path.basename(p)))
total = sum(n for n, _ in sizes)
if want_total and total != want_total:
    bad.append(f"corpus is {total:,} bytes, expected {want_total:,}")
if bad:
    print("\n".join(bad))
    sys.exit(1)
print(f"corpus: {len(sizes)} files / {total // 32:,} positions, warm start ok")
PY
  echo "input check FAILED: nothing was trained"
  exit 2
fi

echo "== engine"
make -C engine -j"$(nproc)" >/dev/null
./engine/trident perftsuite >/dev/null

check_net() {  # net, logfile: incremental vs full-refresh self-check on 100 random games
  local net=$1 log=$2
  [ -s "$net" ] || { echo "missing $net" >> "$log"; return 1; }
  printf 'setoption name EvalFile value %s\nnnuecheck 100\nquit\n' "$net" \
    | ./engine/trident 2>/dev/null | grep -E 'nnuecheck:' | tail -1 | tee -a "$log"
}

arm() {  # name gpu extra trainer flags…
  local name=$1 gpu=$2 log rc=0
  shift 2
  log="$OUT/train-v4-$name.txt"
  echo "== arm $name on GPU $gpu: $*"
  CUDA_VISIBLE_DEVICES=$gpu timeout -k 60 "$HARD_S" "$PY" trainer/train.py \
      --data "${CORPUS[@]}" --init-from "$START" --hidden "$HIDDEN" --batch "$BATCH" --lr "$LR" \
      --wdl "$WDL" --epochs 20 --stream "$STREAM" --decode-workers "$WORKERS" --torch-threads "$TTHREADS" \
      --total-steps "$STEPS" --snapshot-steps "$SNAPS" --save-steps "$SAVE" \
      --out "$OUT/v4-$name.nnue" "$@" > "$log" 2>&1 || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "arm $name exited $rc$( [ "$rc" -eq 124 ] && echo ' (wall-clock guard: keeping the last checkpoint)')"
  fi
  # The trainer exports at every epoch end and on a clean stop; after the guard it may only have the rolling .pt.
  if [ ! -s "$OUT/v4-$name.nnue" ]; then
    echo "arm $name: exporting the last checkpoint"
    "$PY" tools/export_net.py --pt "$OUT/v4-$name.pt" --nnue "$OUT/v4-$name.nnue" >> "$log" 2>&1 || rc=1
  fi
  [ -s "$OUT/v4-$name.nnue" ] || { echo "arm $name produced no network"; return 1; }
  check_net "$OUT/v4-$name.nnue" "$log" | grep -q 'all match' || { echo "arm $name failed nnuecheck"; return 1; }
  grep -E '^(epoch|training stopped)' "$log" | tail -2
  echo "arm $name ok: $(grep -E '^epoch' "$log" | tail -1)"
}

fail=0
arm a 0 &
PA=$!
arm b 1 --block threats --block-hidden 16 &
PB=$!
wait $PA || fail=1
wait $PB || fail=1

echo "== artifacts"
( cd "$OUT" && sha256sum ./* | grep -vE '\./artifacts\.sha256$' > artifacts.sha256 && wc -l < artifacts.sha256 )
"$PY" - "$OUT" "$STEPS" "$HARD_S" "$(( $(date +%s) - T0 ))" <<'PY'
import json, os, re, sys
out, steps, hard, secs = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
res = {"steps_planned": steps, "wall_guard_s": hard, "wall_s": secs, "arms": {}}
for arm in ("a", "b"):
    log = os.path.join(out, f"train-v4-{arm}.txt")
    text = open(log, errors="replace").read() if os.path.exists(log) else ""
    epochs = re.findall(r"^epoch\s+(\d+)\s+train ([\d.]+)\s+val ([\d.]+)", text, re.M)
    stopped = re.search(r"training stopped after ([\d,]+) steps", text)
    res["arms"][arm] = {
        "net": os.path.exists(os.path.join(out, f"v4-{arm}.nnue")),
        "epochs_logged": len(epochs),
        "last_epoch": epochs[-1] if epochs else None,
        "steps_done": int(stopped.group(1).replace(",", "")) if stopped else None,
        "warm_start": ("sparse branch seeded" in text) if arm == "b" else ("no branch" in text),
    }
json.dump(res, open(os.path.join(out, "result.json"), "w"), indent=1)
print(json.dumps(res, indent=1))
PY
echo "job finished in $(( $(date +%s) - T0 ))s"
exit "$fail"

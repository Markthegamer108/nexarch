#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Gen 5 A/B, run inside one Kaggle session with two GPUs (pushed by kaggle/launch-train-g5-ab.sh).
#   arm A (GPU 0): Gen 4 weights + the 26-file corpus (2,042,685,943 positions). This is the h1024 run.
#   arm B (GPU 1): the same + the two G4-pinned pilot files (100,000,000 positions).
# Both arms get identical trainer flags; only --data and --out differ.
#  1. Every input is checked against the pins below. A missing, duplicated, resized or changed file, an unpinned
#     .bin anywhere under the input (e.g. the extra self-play sets or an eval set) or a .train.pt next to the start
#     checkpoint aborts before any training.
#  2. Software and hardware versions go to environment.txt.
#  3. Both arms train at the same time for exactly 750,000 steps, with snapshots at 187,500 / 375,000 / 562,500.
#  4. When both have logged step 8,000, the slower arm's speed (steps 4,000 -> 8,000) projects the finish of the
#     session. Past 10.5 h both arms are stopped; each keeps its last rolling checkpoint (step 8,000 or later),
#     which can be resumed with the same --total-steps. An arm that fails before this point stops the other.
#  5. nnuecheck 100 on both nets; every file in OUT is listed in artifacts.sha256.
# Exit: 0 both arms complete and checked, 1 an arm failed, 2 an input/environment check failed,
#       3 stopped by the time projection.
set -euo pipefail
mkdir -p "${1:?output dir}"
OUT=$(cd "$1" && pwd)
cd "$(dirname "$0")/.."
PY=${PYTHON:-python}
IN=/kaggle/input
STEPS=750000 SNAPS=187500,375000,562500 SAVE=4000 PROBE_FROM=4000 PROBE=8000
LIMIT_S=37800 POST_S=900 POLL=15 GPUS=2
HIDDEN=1024 BATCH=8192 LR=0.0002 WDL=0.4 STREAM=16000000 DEVICE=auto
if [ "${G5AB_SELFTEST:-0}" = 1 ]; then  # local CPU test of this script; the launcher never sets it
  IN=${G5AB_SELFTEST_INPUT:?} LIMIT_S=${G5AB_SELFTEST_LIMIT_S:-37800}
  STEPS=3000 SNAPS=750,1500,2250 SAVE=40 PROBE_FROM=40 PROBE=80 POST_S=0 POLL=1 GPUS=0
  HIDDEN=16 BATCH=256 STREAM=65536 DEVICE=cpu
fi

pins() {  # sha256 bytes role file. corpus: data/eval/holdout-audit.json; pilot: the G4 manifest; start: nets/nexarch-g4.pt
  if [ "${G5AB_SELFTEST:-0}" = 1 ]; then cat "${G5AB_SELFTEST_PINS:?}"; return; fi
  cat <<'PINS'
795cddb7869cc66fe58c8ecc111629eceb9b56e2a0235e57fa269b5e7302905e 13939620160 corpus fishnet-2025-01.bin
043bd78d303c48c7c6336d11dd1dffff63c239a37c796c0d4388d456dbd3a550 1072531872 corpus graded-g3-full.bin
f5406f36c59d6de255aae15eab98df52e1d87fb101f93ef620ea1084d224169c 337451040 corpus lichess-data_0000.bin
3e1d2eb63ef2a6c36734489ca8a8124749449eb4cc8186405d08828c9483d4e4 376955392 corpus lichess-data_0001.bin
1fb1557faa56cce2b561b705ab67d413faad52cff0e6bdfe81410c21987620eb 392198784 corpus lichess-data_0002.bin
95c9fbcbc999bb75761d8ee5dd86fa16308cbba666a09f7a8f9495fd1e9e88cc 401875616 corpus lichess-data_0003.bin
ea36ee4796a0db69f235eb949f73ec9bae01a846cd30d55606d2a148deae3e39 410643072 corpus lichess-data_0004.bin
e711392218d27ad22513f7d6cf3292e551e040cbd08a20098460f99be6886378 416354272 corpus lichess-data_0005.bin
a6f88dab9f72d8b4247089e1e51e02135d2bfd832037a4a303fdedb2e35545e6 424317120 corpus lichess-data_0006.bin
df8baa6d9a31ec2e9729d2717eedad282ea41f4600d65341b4283a6813305fc8 464744160 corpus lichess-data_0007.bin
7235836e0044f02174c5c177fd8834cbef665a36e5ad9cfb6f7919f55b1e0487 555512736 corpus lichess-data_0008.bin
c5e3af9b87a71c905f865a4c8370abc09b9725aa10d4cfefccaaa00775a90cdd 479024288 corpus lichess-data_0009.bin
45fb0d9a7acbfeca6e943bad4ddc5486e07a8c2f8f383008bcdf492b42d8fa9a 479552256 corpus lichess-data_0010.bin
4d5d4d449e00c9934e0b8d1886fd8100f2f15b4ea5a60b8484c636ca4da1e6b9 476915232 corpus lichess-data_0011.bin
18b6b728854605d6ea3f90bea72463e402869814f8e5de7742e2d894cc8425f8 475576480 corpus lichess-data_0012.bin
6b7b0f05c610e7b680402a81ea818c39d653856f4fb5149652438e4e8063308b 477746784 corpus lichess-data_0013.bin
2a5e59e74125b1f30dea908b958f725b27de8500520e119e1ff3dfc5cac9f877 479312384 corpus lichess-data_0014.bin
f129c8d305155abe1898c4bb196d07e6e4dcd0ed0a96ec100f8658780af4b460 495026048 corpus lichess-data_0015.bin
e33ebd1ea8d2d6c887a6a83a118568ed623882849fd5a18dee1be76e1e55981e 502113280 corpus lichess-data_0016.bin
9ab8bc3f827ac90938b733f99b03480f1c6ced8bad11f61b55fb9bc8b37bab4e 528909824 corpus lichess-data_0017.bin
ed70f5ab3229bfcccbea9a6e9d9b4a301869fa4571be8193bd81ebdade1b7c7c 546152608 corpus lichess-data_0018.bin
855be912ff209ecc063aca68d5a7f548bd8453636722669d97612005b1322f28 551909984 corpus lichess-data_0019.bin
5106a17f15eae6763cfb3fe472731d71a1db63305711abdd19640ac56395e4f6 2659256288 corpus selfplay-2026-11-22.bin
2629dc8e7f84fd07ca43a0fa724816175505c00979866b1cb27b3e65ea8b1807 7566517760 corpus t80-2024-01-jan.bin
3de5a6cfec30f884057b2caa2f74a618b22e33cc07a3d5f6da134bb97219135f 13609919008 corpus t80-2024-02-feb.bin
f64e62d73761c367740bb415b787e05e93ab71c364bc0fe9f3f81a8aecf813d9 17245813728 corpus t80-2024-03-mar.bin
6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481 1920000000 pilot pilot-wrongIsRight-60M.calibrated.bin
ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a 1280000000 pilot pilot-nodes5000-40M.calibrated.bin
ee322678b6bfbde0c0a8b15d4a7f6fee128ba9ac4508d1e5400c296aa7c4ff9d 3164415 start nexarch-g4.pt
PINS
}

T0=$(date +%s)
BOOT=0  # how old the session already was when this script started (PID 1 = the container)
if [ "${G5AB_SELFTEST:-0}" != 1 ]; then
  BOOT=$(ps -o etimes= -p 1 2>/dev/null | tr -d ' ' || true)
  case "$BOOT" in '' | *[!0-9]*) BOOT=1800 ;; esac
  [ "$BOOT" -le 1800 ] || BOOT=1800
fi
session() { echo $((BOOT + $(date +%s) - T0)); }

echo "== inputs: checking every file against its pin (sizes, then SHA-256)"
pins > "$OUT/pins.txt"
if ! "$PY" - "$IN" "$OUT" <<'PY'; then
import concurrent.futures, hashlib, json, os, sys
inp, out = sys.argv[1], sys.argv[2]
pins = [line.split() for line in open(f"{out}/pins.txt") if line.strip()]
found = {}
for root, _, files in os.walk(inp, followlinks=True):
    for f in files:
        found.setdefault(f, []).append(os.path.join(root, f))
names = {name for _, _, _, name in pins}
bad = [f"mounted but not pinned: {p}" for f, ps in sorted(found.items()) if f.endswith(".bin") and f not in names for p in ps]
roles = [role for _, _, role, _ in pins]
if (roles.count("corpus"), roles.count("pilot"), roles.count("start"), len(names)) != (26, 2, 1, 29):
    bad.append(f"pins: {roles.count('corpus')} corpus / {roles.count('pilot')} pilot / {roles.count('start')} start "
               f"/ {len(names)} names, expected 26 / 2 / 1 / 29")
paths = {}
for sha, size, role, name in pins:
    ps = found.get(name, [])
    if len(ps) != 1:
        bad.append(f"{name}: found {len(ps)} times, expected once")
    elif os.path.getsize(ps[0]) != int(size):
        bad.append(f"{name}: {os.path.getsize(ps[0]):,} bytes, pinned {int(size):,}")
    else:
        paths[name] = ps[0]
        if role == "start" and os.path.exists(os.path.splitext(ps[0])[0] + ".train.pt"):
            bad.append(f"{name}: a .train.pt lies next to it; the start must be weights only")
if not bad:
    def digest(name):
        h = hashlib.sha256()
        with open(paths[name], "rb") as f:
            for block in iter(lambda: f.read(1 << 24), b""):
                h.update(block)
        return name, h.hexdigest()
    with concurrent.futures.ThreadPoolExecutor(max(1, min(8, os.cpu_count() or 1))) as ex:
        got = dict(ex.map(digest, sorted(paths)))
    bad += [f"{name}: sha256 {got[name]}, pinned {sha}" for sha, _, _, name in pins if got[name] != sha]
if bad:
    print("\n".join(bad))
    sys.exit(1)
json.dump([{"file": n, "role": r, "path": paths[n], "bytes": int(s), "sha256": h} for h, s, r, n in pins],
          open(f"{out}/inputs.json", "w"), indent=1)
corpus = sorted(paths[n] for _, _, r, n in pins if r == "corpus")
pilot = sorted(paths[n] for _, _, r, n in pins if r == "pilot")
open(f"{out}/data-A.txt", "w").write("\n".join(corpus) + "\n")
open(f"{out}/data-B.txt", "w").write("\n".join(sorted(corpus + pilot)) + "\n")
open(f"{out}/start.txt", "w").write(next(paths[n] for _, _, r, n in pins if r == "start") + "\n")
pos = {r: sum(int(s) for _, s, rr, _ in pins if rr == r) // 32 for r in ("corpus", "pilot")}
print(f"all {len(pins)} inputs match their pins: arm A {len(corpus)} files / {pos['corpus']:,} positions, "
      f"arm B {len(corpus) + len(pilot)} files / {pos['corpus'] + pos['pilot']:,} positions")
PY
  echo "input check FAILED: nothing was trained"
  exit 2
fi

echo "== environment"
{
  echo "utc $(date -u +%FT%TZ)  commit ${G5AB_COMMIT:-unknown}  selftest ${G5AB_SELFTEST:-0}  session age at start ${BOOT}s"
  sha256sum trainer/train.py kaggle/train-g5-ab.sh
  uname -srm
  echo "cpus $(nproc); memory: $(free -g | sed -n 2p)"
  nvidia-smi --query-gpu=index,name,driver_version,memory.total --format=csv,noheader 2>&1 || echo "nvidia-smi: unavailable"
  "$PY" -c 'import sys, numpy, torch; c = torch.cuda; print("python", sys.version.split()[0], "| numpy", numpy.__version__,
"| torch", torch.__version__, "| cuda", torch.version.cuda, "| cudnn", torch.backends.cudnn.version(),
"| gpus", c.device_count(), [c.get_device_name(i) for i in range(c.device_count())])'
} 2>&1 | tee "$OUT/environment.txt" || { echo "environment check FAILED: see environment.txt"; exit 2; }
N_GPU=$("$PY" -c 'import torch; print(torch.cuda.device_count())' || echo 0)
[ "$N_GPU" -ge "$GPUS" ] || { echo "environment check FAILED: $N_GPU GPU(s), $GPUS needed"; exit 2; }
"$PY" trainer/train.py --help | grep -q -- --total-steps || { echo "environment check FAILED: no --total-steps"; exit 2; }

mapfile -t DATA_A < "$OUT/data-A.txt"
mapfile -t DATA_B < "$OUT/data-B.txt"
START=$(cat "$OUT/start.txt")
FLAGS=(--resume "$START" --hidden "$HIDDEN" --batch "$BATCH" --lr "$LR" --wdl "$WDL" --stream "$STREAM"
       --device "$DEVICE" --save-steps "$SAVE" --total-steps "$STEPS" --snapshot-steps "$SNAPS")
echo "== training: arm A ${#DATA_A[@]} files on GPU 0, arm B ${#DATA_B[@]} files on GPU 1; flags: ${FLAGS[*]}" \
  | tee -a "$OUT/environment.txt"
CUDA_VISIBLE_DEVICES=0 "$PY" trainer/train.py --data "${DATA_A[@]}" "${FLAGS[@]}" --out "$OUT/ab-A.nnue" \
  > "$OUT/train-ab-A.txt" 2>&1 &
PID_A=$!
CUDA_VISIBLE_DEVICES=1 "$PY" trainer/train.py --data "${DATA_B[@]}" "${FLAGS[@]}" --out "$OUT/ab-B.nnue" \
  > "$OUT/train-ab-B.txt" 2>&1 &
PID_B=$!

project() {  # prints "stop" or "continue" once both arms have logged step PROBE, and writes projection.json
  "$PY" - "$OUT" "$PROBE_FROM" "$PROBE" "$STEPS" "$LIMIT_S" "$POST_S" "$(session)" <<'PY' || true
import json, re, sys
out, (a, b, steps, limit, post, elapsed) = sys.argv[1], map(int, sys.argv[2:8])
rates = {}
for arm in "AB":
    try:
        text = open(f"{out}/train-ab-{arm}.txt").read()
    except OSError:
        sys.exit(0)
    t = {int(s.replace(",", "")): int(x) for s, x in re.findall(r"checkpoint step ([\d,]+) at (\d+)s", text)}
    if a not in t or b not in t:
        sys.exit(0)
    rates[arm] = max(t[b] - t[a], 0) / (b - a)
finish = elapsed + (steps - b) * max(rates.values()) + post
decision = "stop" if finish > limit else "continue"
json.dump({"seconds_per_step": rates, "session_elapsed_s": elapsed, "remaining_steps": steps - b,
           "post_training_s": post, "projected_finish_h": round(finish / 3600, 2), "limit_h": round(limit / 3600, 2),
           "decision": decision}, open(f"{out}/projection.json", "w"), indent=1)
print(decision)
PY
}

RC_A="" RC_B="" DECIDED=0 STOPPED=0 EARLY=0
while [ -z "$RC_A" ] || [ -z "$RC_B" ]; do
  if [ -z "$RC_A" ] && ! kill -0 "$PID_A" 2>/dev/null; then RC_A=0; wait "$PID_A" || RC_A=$?; fi
  if [ -z "$RC_B" ] && ! kill -0 "$PID_B" 2>/dev/null; then RC_B=0; wait "$PID_B" || RC_B=$?; fi
  if [ "$DECIDED" = 0 ]; then
    if [ "${RC_A:-0}" != 0 ] || [ "${RC_B:-0}" != 0 ]; then
      echo "an arm failed before the step-$PROBE projection (A ${RC_A:-running}, B ${RC_B:-running}): stopping both"
      kill -TERM "$PID_A" "$PID_B" 2>/dev/null || true
      DECIDED=1 EARLY=1
    else
      D=$(project)
      if [ -n "$D" ]; then
        DECIDED=1
        echo "== projection at step $PROBE: $D: $(tr -d '\n ' < "$OUT/projection.json")"
        if [ "$D" = stop ]; then
          kill -TERM "$PID_A" "$PID_B" 2>/dev/null || true
          STOPPED=1
        fi
      fi
    fi
  fi
  if [ -z "$RC_A" ] || [ -z "$RC_B" ]; then sleep "$POLL"; fi
done
echo "== trainers exited: A $RC_A, B $RC_B"

check_arm() {  # arm rc -> prints "yes" if the arm reached STEPS with all snapshots and passes nnuecheck 100
  local arm=$1 rc=$2 line
  [ "$rc" = 0 ] && [ "$STOPPED" = 0 ] && [ "$EARLY" = 0 ] || { echo no; return; }
  "$PY" - "$OUT" "$arm" "$STEPS" "$SNAPS" <<'PY' >&2 || { echo no; return; }
import json, os, sys
out, arm, steps, snaps = sys.argv[1], sys.argv[2], int(sys.argv[3]), [int(s) for s in sys.argv[4].split(",")]
step = json.load(open(f"{out}/ab-{arm}.state.json"))["step"]
missing = [s for s in snaps if not os.path.exists(f"{out}/ab-{arm}.s{s}.pt")]
if step != steps or missing or not os.path.exists(f"{out}/ab-{arm}.nnue"):
    sys.exit(f"arm {arm}: step {step} of {steps}, missing snapshots {missing}")
PY
  line=$(printf 'setoption name EvalFile value %s\nnnuecheck 100\n' "$OUT/ab-$arm.nnue" | ./engine/nexarch | tail -1 || true)
  echo "$line" > "$OUT/nnuecheck-ab-$arm.txt"
  echo "arm $arm nnuecheck: $line" >&2
  case "$line" in *"all match"*) echo yes ;; *) echo no ;; esac
}
OK_A=$(check_arm A "$RC_A")
OK_B=$(check_arm B "$RC_B")
printf '{"stopped_by_projection": %s, "early_failure": %s, "A": {"exit": %s, "complete": "%s"}, "B": {"exit": %s, "complete": "%s"}}\n' \
  "$([ "$STOPPED" = 1 ] && echo true || echo false)" "$([ "$EARLY" = 1 ] && echo true || echo false)" \
  "$RC_A" "$OK_A" "$RC_B" "$OK_B" | tee "$OUT/result.json"
(cd "$OUT" && find . -maxdepth 1 -type f ! -name run.log ! -name artifacts.sha256 -printf '%f\n' | LC_ALL=C sort \
  | xargs -r sha256sum > artifacts.sha256)
echo "== artifacts: $(wc -l < "$OUT/artifacts.sha256") files in artifacts.sha256"
if [ "$STOPPED" = 1 ]; then echo "STOPPED by the time projection: each arm kept its last checkpoint (step >= $PROBE)"; exit 3; fi
if [ "$OK_A" = yes ] && [ "$OK_B" = yes ]; then echo "both arms complete: $STEPS steps, snapshots, nnuecheck"; exit 0; fi
echo "FAILED: arm A complete=$OK_A, arm B complete=$OK_B"
exit 1

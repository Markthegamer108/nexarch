#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Clean-checkout checks for the g5-ab branch (experiments/gen5-ab/BRANCH-PLAN.md, section 6).
#   bash clean-checkout-checks.sh W [R]
#     W  the g5-ab worktree, after both commits
#     R  the main tree, which holds the gitignored local inputs (default /home/mark/projects/nexarch)
#
# Links the gitignored local inputs from R into W, then runs checks C1-C7 and prints PASS or FAIL for each.
# Exit 0 only if every check passes. It contacts nothing, pushes nothing and commits nothing. It writes only
# gitignored files in W: links under data/, engines/ and nets/, a .venv link, engine/nexarch and kaggle-out/.
# If W is not a git checkout (a rehearsal on an exported tree), C1 and C6 are skipped and the baseline
# trainer for test_total_steps is read from R's object database.
set -uo pipefail
W=$(cd "${1:?usage: $0 WORKTREE [MAIN_TREE]}" && pwd)
R=$(cd "${2:-/home/mark/projects/nexarch}" && pwd)
P=$R/experiments/gen5-ab/branch-plan
T=$(mktemp -d)
FAILS=0 SKIPS=0
pass() { echo "PASS $*"; }
fail() { echo "FAIL $*"; FAILS=$((FAILS + 1)); }
skip() { echo "SKIP $*"; SKIPS=$((SKIPS + 1)); }
cd "$W"
GIT=0
[ "$(git rev-parse --show-toplevel 2>/dev/null)" = "$W" ] && GIT=1
planned() {
  { cut -c67- "$P/commit1.sha256"; cut -c67- "$P/commit2.sha256"; (cd "$R" && find experiments/gen5-ab/branch-plan -type f); } \
    | LC_ALL=C sort
}

# Gitignored local inputs that the branch refers to but does not contain.
[ -e .venv ] || ln -s "$R/.venv" .venv
mkdir -p data/eval engines/bin
for f in data/eval/holdout-audit.json data/data-g4a-2026-11-24.bin data/smoke.bin engines/bin/stockfish \
         nets/nexarch-g4.pt; do
  [ -e "$f" ] || ln -s "$R/$f" "$f"
done

echo "== C1 tree state"
if [ "$GIT" = 1 ]; then
  [ "$(git rev-parse --abbrev-ref HEAD)" = g5-ab ] && pass "C1a branch g5-ab" || fail "C1a not on branch g5-ab"
  git merge-base --is-ancestor 0bc1f5d HEAD && [ "$(git rev-list --count 0bc1f5d..HEAD)" = 2 ] \
    && pass "C1b two commits on top of 0bc1f5d" || fail "C1b expected exactly two commits on top of 0bc1f5d"
  [ -z "$(git status --porcelain --untracked-files=no)" ] && pass "C1c no uncommitted changes to tracked files" \
    || fail "C1c uncommitted changes: $(git status --porcelain --untracked-files=no | head -3 | tr '\n' ' ')"
  [ -z "$(git status --porcelain -- engine/Makefile engine/src trainer tools kaggle nets openings)" ] \
    && pass "C1d the launcher's bundled paths are clean" || fail "C1d bundled paths not clean"
  git diff --quiet 0bc1f5d HEAD -- engine/Makefile engine/src && pass "C1e engine/ equals 0bc1f5d" \
    || fail "C1e engine/ differs from 0bc1f5d"
  diff <(git diff --name-only 0bc1f5d HEAD | LC_ALL=C sort) <(planned) > "$T/c1f.diff" \
    && pass "C1f changed files = the plan ($(planned | wc -l) files)" || fail "C1f changed files differ from the plan: see $T/c1f.diff"
else
  skip "C1 (not a git checkout)"
fi

echo "== C2 content equals the plan"
if [ "$GIT" = 1 ]; then
  mkdir "$T/head" && git archive HEAD | tar -x -C "$T/head"
  (cd "$T/head" && sha256sum -c --quiet "$P/commit1.sha256" "$P/commit2.sha256") > "$T/c2.txt" 2>&1 \
    && pass "C2 committed bytes match commit1.sha256 and commit2.sha256" || fail "C2 committed bytes differ: see $T/c2.txt"
else
  sha256sum -c --quiet "$P/commit1.sha256" "$P/commit2.sha256" > "$T/c2.txt" 2>&1 \
    && pass "C2 files match commit1.sha256 and commit2.sha256" || fail "C2 files differ: see $T/c2.txt"
fi

echo "== C4 engine (built before the tests, which use it)"
if make -C engine -j"$(nproc)" > "$T/make.log" 2>&1; then
  pass "C4a engine builds"
  ./engine/nexarch perftsuite deep 2>&1 | tail -1 | grep -q 'all passed' && pass "C4b perftsuite deep" || fail "C4b perft"
  REL=$R/experiments/bin/nexarch-base-0bc1f5d
  bench() { printf '%s\nbench\nquit\n' "$2" | "$1" 2>&1 | awk '/^Bench/ {print $2}'; }
  for opt in "" "setoption name EvalFile value nets/nexarch-g4.nnue"; do
    a=$(bench ./engine/nexarch "$opt") b=$(bench "$REL" "$opt") net=default
    [ -n "$opt" ] && net="Gen 4 net"
    [ -n "$a" ] && [ "$a" = "$b" ] && pass "C4c bench ($net) $a nodes = release binary" \
      || fail "C4c bench ($net) $a nodes, release binary $b"
  done
else
  fail "C4a engine build: see $T/make.log"
fi

echo "== C3 tests"
for t in tests/test_*.py tests/test_*.sh; do
  n=$(basename "$t")
  case "$t" in
    *.py) if [ "$GIT" = 1 ]; then timeout 1800 .venv/bin/python "$t" -v > "$T/$n.log" 2>&1
          else GIT_DIR=$R/.git timeout 1800 .venv/bin/python "$t" -v > "$T/$n.log" 2>&1; fi ;;
    *.sh) timeout 1800 bash "$t" > "$T/$n.log" 2>&1 ;;
  esac
  rc=$?
  if [ "$rc" != 0 ]; then fail "C3 $n exit $rc: see $T/$n.log"
  elif grep -q -i 'skipped' "$T/$n.log"; then fail "C3 $n skipped tests: $(grep -i -m1 'skipped' "$T/$n.log" | cut -c1-120)"
  else pass "C3 $n"; fi
done

echo "== C5 kernel script self-test (CPU, tiny fixture)"
F=$T/selftest
mkdir -p "$F/start"
if .venv/bin/python -I - "$W" "$F" <<'PY' > "$T/fixture.log" 2>&1; then
import hashlib, os, re, shutil, subprocess, sys
W, F = sys.argv[1], sys.argv[2]
block = re.search(r"cat <<'PINS'\n(.*?)\nPINS\n", open(f"{W}/kaggle/train-g5-ab.sh").read(), re.S).group(1)
names = [(l.split()[2], l.split()[3]) for l in block.splitlines() if l.strip()]
def slug(name):
    for key, s in (("fishnet", "nexarch-fishnet-2025-01"), ("graded", "nexarch-graded-g3"),
                   ("lichess", "nexarch-lichess-evals"), ("selfplay", "nexarch-selfplay-2026-11-22"),
                   ("t80-2024-01", "nexarch-t80-2024-01-jan"), ("t80-2024-02", "nexarch-t80-2024-02-feb"),
                   ("t80-2024-03", "nexarch-t80-2024-03-mar"), ("pilot", "nexarch-mb-pilot-100m"),
                   ("nexarch-g4", "nexarch-g4-checkpoint")):
        if key in name:
            return s
    raise SystemExit(f"no dataset for {name}")
src = open(f"{W}/data/data-g4a-2026-11-24.bin", "rb").read(28 * 3000 * 32)
open(f"{F}/start/seed.bin", "wb").write(src[:3000 * 32])
r = subprocess.run([f"{W}/.venv/bin/python", f"{W}/trainer/train.py", "--data", f"{F}/start/seed.bin",
                    "--out", f"{F}/start/start.nnue", "--hidden", "16", "--batch", "256", "--stream", "65536",
                    "--total-steps", "10", "--device", "cpu"], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
pins, k = [], 0
for role, name in names:
    d = f"{F}/input/datasets/markthegamer108/{slug(name)}"
    os.makedirs(d, exist_ok=True)
    if role == "start":
        shutil.copyfile(f"{F}/start/start.pt", f"{d}/{name}")
    else:
        open(f"{d}/{name}", "wb").write(src[k * 96000:(k + 1) * 96000])
        k += 1
    data = open(f"{d}/{name}", "rb").read()
    pins.append(f"{hashlib.sha256(data).hexdigest()} {len(data)} {role} {name}")
open(f"{F}/pins.txt", "w").write("\n".join(pins) + "\n")
print(f"fixture: {len(pins)} pinned files ({k} data files of 3,000 positions, 1 hidden-16 start)")
PY
  for c in tamper extra sidecar; do cp -r "$F/input" "$F/input-$c"; done
  printf '\xff' | dd of="$F/input-tamper/datasets/markthegamer108/nexarch-lichess-evals/lichess-data_0007.bin" \
    bs=1 seek=1000 conv=notrunc status=none
  mkdir -p "$F/input-extra/datasets/markthegamer108/nexarch-selfplay-aws-2026-11-23"
  head -c 96000 data/data-g4a-2026-11-24.bin \
    > "$F/input-extra/datasets/markthegamer108/nexarch-selfplay-aws-2026-11-23/selfplay-aws-2026-11-23.bin"
  cp "$F/start/start.train.pt" "$F/input-sidecar/datasets/markthegamer108/nexarch-g4-checkpoint/nexarch-g4.train.pt"
  run() {  # case input expected-exit [time limit]
    PYTHON=$W/.venv/bin/python G5AB_SELFTEST=1 G5AB_SELFTEST_PINS=$F/pins.txt G5AB_SELFTEST_INPUT=$2 \
      G5AB_SELFTEST_LIMIT_S=${4:-37800} bash kaggle/train-g5-ab.sh "$F/out-$1" > "$F/run-$1.log" 2>&1
    local rc=$?
    [ "$rc" = "$3" ] && pass "C5 $1: exit $rc ($(grep -E 'both arms complete|STOPPED|FAILED' "$F/run-$1.log" | tail -1 | cut -c1-70))" \
      || fail "C5 $1: exit $rc, expected $3: see $F/run-$1.log"
  }
  run ok "$F/input" 0
  (cd "$F/out-ok" && sha256sum -c --quiet artifacts.sha256) && pass "C5 ok: artifacts.sha256 verifies" \
    || fail "C5 ok: artifacts.sha256"
  run stop "$F/input" 3 0
  run tamper "$F/input-tamper" 2
  run extra "$F/input-extra" 2
  run sidecar "$F/input-sidecar" 2
else
  fail "C5 fixture: see $T/fixture.log"
fi

echo "== C6 launcher dry run"
if [ "$GIT" = 1 ]; then
  bash kaggle/launch-train-g5-ab.sh > "$T/launch-dry.log" 2>&1
  rc=$?
  if [ "$rc" = 0 ] && grep -q '^pins: 29 files match' "$T/launch-dry.log" \
     && grep -q 'bundled paths: clean; engine/ vs release 0bc1f5d: same' "$T/launch-dry.log" \
     && ! grep -q 'push would be refused' "$T/launch-dry.log"; then
    pass "C6 dry run: pins match, bundled paths clean, engine = 0bc1f5d, push not refused"
  else
    fail "C6 dry run (exit $rc): see $T/launch-dry.log"
  fi
else
  skip "C6 (not a git checkout)"
fi

echo "== C7 pinned manifests"
.venv/bin/python -I experiments/mb-pilot/g4_verify.py . experiments/mb-pilot/g4/pilot-mixture-manifest.json \
  "$T/g4-verify.json" > "$T/g4-verify.out" 2>&1
.venv/bin/python -I -c '
import json, sys
r = json.load(open(sys.argv[1]))
n, m = sum(r["checks"].values()), len(r["checks"])
print(f"{n} of {m}")
sys.exit(0 if r["all_checks_pass"] and (n, m) == (25, 25) else 1)' "$T/g4-verify.json" > "$T/g4-count.txt" 2>&1 \
  && pass "C7a g4_verify.py: $(cat "$T/g4-count.txt") checks" || fail "C7a g4_verify.py: see $T/g4-verify.out"
.venv/bin/python -I - <<'PY' && pass "C7b eval-g5-ab and the nodes5000 endgame probe match their manifests" \
  || fail "C7b frozen evaluation files"
import hashlib, json, sys
def h(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()
m = json.load(open("experiments/gen5-ab/eval/eval-g5-ab.json"))["result"]
want = "b8441f464f1ee88f6e1b9366d7f5083a949bda56bbb1b5bdbf9966466e43ff88"
bad = [] if h(m["path"]) == m["sha256"] == want else [m["path"]]
d = "experiments/gen5-ab/eval/nodes5000-endgame/"
files = json.load(open(d + "manifest.json"))["files"]
bad += [f for f, sha in files.items() if h(d + f) != sha]
print(f"eval-g5-ab.bin and {len(files)} probe files; mismatches: {bad}")
sys.exit(1 if bad else 0)
PY

echo "== $FAILS failed, $SKIPS skipped; logs in $T"
[ "$FAILS" = 0 ]

#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Gen 5 A/B launcher: one Kaggle session with two T4 GPUs runs kaggle/train-g5-ab.sh.
#   arm A = the h1024 run (Gen 4 start, 26-file corpus); arm B = the same plus the 100M-position pilot.
#
#   bash kaggle/launch-train-g5-ab.sh             dry run (default): every local check, builds the job under
#                                                 kaggle-out/NAME-dryrun, contacts nothing, pushes nothing
#   bash kaggle/launch-train-g5-ab.sh --push      the same checks, then refuses unless the bundled code is
#                                                 committed, engine/ equals release 0bc1f5d, the pilot dataset
#                                                 is ready, the GPU quota is >= 720 min and NAME does not exist
#   bash kaggle/launch-train-g5-ab.sh --collect   downloads the finished kernel's output and verifies
#                                                 artifacts.sha256
#
# Checks: the extra self-play sets are never mounted; the G4 manifest is the pinned one; every pin inside
# kaggle/train-g5-ab.sh equals data/eval/holdout-audit.json (26 corpus files), the G4 manifest (2 pilot files)
# and nets/nexarch-g4.pt. kaggle/job.py only bundles the kaggle/ scripts it lists, so train-g5-ab.sh travels in
# the job's first command (gzip + base64) and is checked against its SHA-256 before it runs.
set -euo pipefail
cd "$(dirname "$0")/.."
MODE=${1:---dry-run}
case "$MODE" in --dry-run | --push | --collect) ;; *) echo "usage: $0 [--dry-run | --push | --collect]"; exit 2 ;; esac
NAME=${G5AB_NAME:-nexarch-train-g5-ab}
OWNER=markthegamer108
PILOT=${G5AB_PILOT_DATASET:-$OWNER/nexarch-mb-pilot-100m}
RELEASE=0bc1f5d
MANIFEST=experiments/mb-pilot/g4/pilot-mixture-manifest.json
MANIFEST_SHA=0fb64bda4a0d51ef1bbbda4ff120d3d008aa7a96e8cf575f9c95bb25e19c42cf
QUOTA_NEED=720
SCRIPT=kaggle/train-g5-ab.sh
DATASETS=("$OWNER/nexarch-g4-checkpoint" "$OWNER/nexarch-graded-g3" "$OWNER/nexarch-t80-2024-01-jan"
          "$OWNER/nexarch-t80-2024-02-feb" "$OWNER/nexarch-t80-2024-03-mar" "$OWNER/nexarch-lichess-evals"
          "$OWNER/nexarch-fishnet-2025-01" "$OWNER/nexarch-selfplay-2026-11-22" "$PILOT")
export LOG=kaggle-out/launch-$NAME.log
mkdir -p kaggle-out
. kaggle/lib.sh
fail() { echo "REFUSED: $*"; say "$NAME: refused: $*"; exit 1; }

if [ "$MODE" = --collect ]; then
  ST=$(kernel_state "$NAME")
  echo "$NAME: ${ST:-not found}"
  case "$ST" in COMPLETE | ERROR) ;; *) echo "not finished: nothing collected"; exit 1 ;; esac
  D=kaggle-out/$NAME/collected
  mkdir -p "$D"
  $KAGGLE kernels output "$OWNER/$NAME" -p "$D" >> "$LOG" 2>&1 || fail "download of the kernel output failed"
  [ -f "$D/artifacts.sha256" ] || fail "no artifacts.sha256 in $D"
  (cd "$D" && sha256sum -c --quiet artifacts.sha256) || fail "artifacts in $D do not match artifacts.sha256"
  echo "all $(wc -l < "$D/artifacts.sha256") artifacts verified in $D"
  cat "$D/result.json" 2>/dev/null || true
  say "$NAME: collected and verified $D"
  exit 0
fi

for d in "${DATASETS[@]}"; do
  case "$d" in *selfplay-aws-2026-11-23 | *selfplay-2026-11-24) fail "$d must not be mounted" ;; esac
done
[ "$(sha256sum < "$MANIFEST" | cut -d' ' -f1)" = "$MANIFEST_SHA" ] || fail "$MANIFEST is not the pinned G4 manifest"
.venv/bin/python -I - "$SCRIPT" data/eval/holdout-audit.json "$MANIFEST" nets/nexarch-g4.pt <<'PY' \
  || fail "the pins in $SCRIPT do not match the pinned manifests"
import hashlib, json, os, re, sys
script, audit, manifest, start = sys.argv[1:5]
block = re.search(r"cat <<'PINS'\n(.*?)\nPINS\n", open(script).read(), re.S).group(1)
rows = [line.split() for line in block.splitlines() if line.strip()]
got = {name: (sha, int(size), role) for sha, size, role, name in rows}
want = {os.path.basename(f["path"]): (f["sha256"], f["bytes"], "corpus") for f in json.load(open(audit))["files"]}
want.update({s["file"]: (s["sha256"], s["bytes"], "pilot") for s in json.load(open(manifest))["shards"]})
want["nexarch-g4.pt"] = (hashlib.sha256(open(start, "rb").read()).hexdigest(), os.path.getsize(start), "start")
bad = sorted(n for n in set(got) | set(want) if got.get(n) != want.get(n))
roles = [r for _, _, r in got.values()]
if bad or len(rows) != len(got) or (roles.count("corpus"), roles.count("pilot"), roles.count("start")) != (26, 2, 1):
    sys.exit(f"pin mismatch: {bad or 'counts'}")
print(f"pins: {len(rows)} files match holdout-audit.json, the G4 manifest and nets/nexarch-g4.pt")
PY

COMMIT=$(git rev-parse HEAD)
DIRTY=$(git status --porcelain -- engine/Makefile engine/src trainer tools kaggle nets openings)
ENGINE=same
git diff --quiet "$RELEASE" HEAD -- engine/Makefile engine/src || ENGINE=differs
echo "commit $COMMIT; bundled paths: $([ -z "$DIRTY" ] && echo clean || echo NOT clean); engine/ vs release $RELEASE: $ENGINE"
[ -z "$DIRTY" ] || echo "$DIRTY"

SHA=$(sha256sum "$SCRIPT" | cut -d' ' -f1)
PAYLOAD=$(gzip -9n < "$SCRIPT" | base64 -w0)
[ "$(echo "$PAYLOAD" | base64 -d | gunzip | sha256sum | cut -d' ' -f1)" = "$SHA" ] || fail "payload does not decode to $SCRIPT"
CMD1="echo $PAYLOAD | base64 -d | gunzip > $SCRIPT && echo '$SHA  $SCRIPT' | sha256sum -c -"
CMD2="G5AB_COMMIT=$COMMIT bash $SCRIPT {out}"
ARGS=(--name "$NAME" --gpu --cmd "$CMD1" --cmd "$CMD2")
for d in "${DATASETS[@]}"; do ARGS+=(--dataset "$d"); done

record() {  # job file, record dir: what was (or would have been) pushed
  mkdir -p "$2"
  .venv/bin/python -I - "$1" "$2/launch.json" "$MODE" "$COMMIT" "$SHA" "$ENGINE" "${DIRTY:+dirty}" "${DATASETS[@]}" <<'PY'
import hashlib, json, sys, time
job, out, mode, commit, sha, engine, dirty, *datasets = sys.argv[1:]
json.dump({"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "mode": mode, "commit": commit,
           "bundled_paths_clean": not dirty, "engine_equals_release_0bc1f5d": engine == "same",
           "train_g5_ab_sha256": sha, "job_file": job, "job_file_sha256": hashlib.sha256(open(job, "rb").read()).hexdigest(),
           "datasets": datasets}, open(out, "w"), indent=1)
print(f"recorded {out}")
PY
}

if [ "$MODE" = --dry-run ]; then
  DIR=kaggle-out/$NAME-dryrun
  .venv/bin/python kaggle/job.py "${ARGS[@]}" --dir "$DIR"
  record "$DIR/$NAME.py" "$DIR"
  echo "dry run: job written to $DIR; nothing was contacted or pushed"
  if [ -n "$DIRTY" ] || [ "$ENGINE" != same ]; then
    echo "--push would be refused: commit the G5 changes on a branch whose engine/ equals $RELEASE"
  fi
  exit 0
fi

[ -z "$DIRTY" ] || fail "uncommitted changes in the bundled paths"
[ "$ENGINE" = same ] || fail "engine/ differs from release $RELEASE"
[ -z "$(kernel_state "$NAME")" ] || fail "$NAME already exists on Kaggle"
[ "$($KAGGLE datasets status "$PILOT" 2>&1 | tail -1)" = ready ] || fail "pilot dataset $PILOT is not ready"
REM=$(quota_minutes)
[ "${REM:-0}" -ge "$QUOTA_NEED" ] || fail "GPU quota ${REM:-0} min, $QUOTA_NEED min needed"
say "$NAME: quota $REM min, commit $COMMIT, train-g5-ab.sh $SHA: pushing"
push_kernel "$NAME" 40 .venv/bin/python kaggle/job.py "${ARGS[@]}" --push || fail "push failed"
record "kaggle/jobs/$NAME/$NAME.py" "kaggle-out/$NAME"
echo "pushed $NAME. When it has finished: bash $0 --collect"

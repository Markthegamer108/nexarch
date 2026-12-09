#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Launch the NXNN v4 threat-branch A/B on one Kaggle session (two T4 GPUs, free, ~10.5 h).
#   arm A = Gen 5 warm start, no branch (control)      arm B = Gen 5 warm start + --block threats
#   bash kaggle/launch-train-v4-ab.sh            dry run: write the job, contact nothing
#   bash kaggle/launch-train-v4-ab.sh --push     check quota/datasets, then push the kernel
#   bash kaggle/launch-train-v4-ab.sh --collect  download the finished output and verify artifacts.sha256
set -euo pipefail
cd "$(dirname "$0")/.."
MODE=${1:---dry-run}
case "$MODE" in --dry-run | --push | --collect) ;; *) echo "usage: $0 [--dry-run | --push | --collect]"; exit 2 ;; esac
NAME=${V4_NAME:-nexarch-train-v4-ab}
OWNER=markthegamer108
export KAGGLE=${KAGGLE:-/home/mark/projects/nexarch/.venv/bin/kaggle}
KPY=${KPY:-/home/mark/projects/nexarch/.venv/bin/python}
QUOTA_NEED=660          # one ~10.5 h session (~630 min); refuse if the week cannot pay for it
OUTDIR=kaggle-out/$NAME
mkdir -p kaggle-out

DATASETS=("$OWNER/nexarch-graded-g3" "$OWNER/nexarch-t80-2024-01-jan" "$OWNER/nexarch-t80-2024-02-feb"
          "$OWNER/nexarch-t80-2024-03-mar" "$OWNER/nexarch-lichess-evals" "$OWNER/nexarch-fishnet-2025-01"
          "$OWNER/nexarch-selfplay-2026-11-22" "$OWNER/nexarch-ab-B-pt")

state() { "$KAGGLE" kernels status "$OWNER/$NAME" 2>&1 | tail -1 | grep -o '"KernelWorkerStatus\.[A-Z_]*"' | tr -d '"' | sed 's/^KernelWorkerStatus\.//'; }
quota_minutes() {
  local raw
  raw=$("$KAGGLE" quota 2>/dev/null | awk '$1 == "GPU" {print $3}')
  "$KPY" -c "import re,sys; m=re.fullmatch(r'([0-9.]+)([hdm])', '$raw'.strip()); print(int(float(m.group(1))*{'d':1440,'h':60,'m':1}[m.group(2)]) if m else 0)"
}

if [ "$MODE" = --collect ]; then
  ST=$(state)
  echo "$NAME: ${ST:-not found}"
  case "$ST" in COMPLETE | ERROR) ;; *) echo "not finished: nothing collected"; exit 1 ;; esac
  D=$OUTDIR/collected
  mkdir -p "$D"
  "$KAGGLE" kernels output "$OWNER/$NAME" -p "$D" >/dev/null || { echo "download of the kernel output failed"; exit 1; }
  [ -f "$D/artifacts.sha256" ] || { echo "no artifacts.sha256 in $D"; exit 1; }
  ( cd "$D" && sha256sum -c --quiet artifacts.sha256 ) || { echo "artifacts do not match artifacts.sha256"; exit 1; }
  echo "verified $(wc -l < "$D/artifacts.sha256") artifacts in $D"
  cat "$D/result.json" 2>/dev/null || true
  exit 0
fi

if [ "$MODE" = --dry-run ]; then
  "$KPY" kaggle/job.py --name "$NAME" --gpu --cmd "bash kaggle/train-v4-ab.sh {out}" --dir "$OUTDIR-dryrun" \
    $(for d in "${DATASETS[@]}"; do printf -- '--dataset %s ' "$d"; done)
  echo "dry run: job written to $OUTDIR-dryrun; nothing was contacted or pushed"
  exit 0
fi

[ -z "$(state)" ] || { echo "REFUSED: $NAME already exists on Kaggle ($(state))"; exit 1; }
for d in "${DATASETS[@]}"; do
  s=$("$KAGGLE" datasets status "$d" 2>&1 | tail -1)
  [ "$s" = ready ] || { echo "REFUSED: dataset $d is '$s', not ready"; exit 1; }
done
REM=$(quota_minutes)
[ "${REM:-0}" -ge "$QUOTA_NEED" ] || { echo "REFUSED: GPU quota ${REM:-0} min, $QUOTA_NEED min needed"; exit 1; }
echo "quota ${REM} min; pushing $NAME (arm A control, arm B threats, 2x T4, ${V4_STEPS:-600000} steps)"
mkdir -p "$OUTDIR"
"$KPY" kaggle/job.py --name "$NAME" --gpu --cmd "bash kaggle/train-v4-ab.sh {out}" --push \
  $(for d in "${DATASETS[@]}"; do printf -- '--dataset %s ' "$d"; done) || { echo "push failed"; exit 1; }
"$KPY" - "$OUTDIR/launch.json" "$NAME" "$REM" "${DATASETS[@]}" <<'PY'
import json, sys, time
out, name, quota, *datasets = sys.argv[1:]
json.dump({"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "name": name,
           "quota_min": int(quota), "datasets": datasets}, open(out, "w"), indent=1)
PY
echo "pushed. When it finishes: bash $0 --collect"

#!/usr/bin/env python3
"""Freeze the Gen 5 A/B evaluation set: eval-g5-unseen minus every position that also occurs in the pilot.

usage: freeze_eval_subset.py REPO_DIR PILOT_DIR OUT_DIR

- The overlap is found with tools/audit_holdout.py, unchanged: Holdout + scan, the key of the corpus holdout
  audit (piece placement + side to move, direct and colour-mirrored). audit() is never called, so nothing under
  data/eval is written.
- The source must be the audited eval-g5-unseen.bin, and both pilot shards must equal their G4 pins.
- The subset keeps the source order. Its count and SHA-256 must equal the approved values, otherwise nothing is
  written.
- Writes OUT/eval-g5-ab.bin and OUT/eval-g5-ab.json, both read-only, and never overwrites them.
"""
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

SOURCE = "data/eval/eval-g5-unseen.bin"
SOURCE_SHA = "3398bf15f5fdbbcb308b67f5295bf8fb8e7ff983979c68258460bd27154733de"
PILOT = {"pilot-wrongIsRight-60M.calibrated.bin": "6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481",
         "pilot-nodes5000-40M.calibrated.bin": "ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a"}
APPROVED = (201_441, "b8441f464f1ee88f6e1b9366d7f5083a949bda56bbb1b5bdbf9966466e43ff88")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_blob(path):
    data = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def main():
    repo, pilot_dir, out = (Path(a).resolve() for a in sys.argv[1:4])
    sys.path.insert(0, str(repo / "tools"))
    import audit_holdout as ah

    dst, man = out / "eval-g5-ab.bin", out / "eval-g5-ab.json"
    if dst.exists() or man.exists():
        raise SystemExit(f"{out} already holds a frozen set: refusing to overwrite")
    data = (repo / SOURCE).read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
        raise SystemExit(f"{SOURCE} is not the audited holdout")
    audit = json.load(open(repo / "data/eval/holdout-audit.json"))
    if audit["clean_sha256"] != SOURCE_SHA or audit["clean_positions"] != len(data) // 32:
        raise SystemExit("holdout-audit.json does not describe this holdout")

    holdout = ah.Holdout(data)
    scans = {}
    for name, pin in PILOT.items():
        r = ah.scan(pilot_dir / name, holdout, 262_144)
        if r["sha256"] != pin:
            raise SystemExit(f"{name}: sha256 {r['sha256']} is not the G4 pin {pin}")
        scans[name] = {"path": str(pilot_dir / name), **r}
    seen = holdout.seen.copy()
    rec = np.frombuffer(data, dtype=ah.RECORD)
    subset = rec[~seen].tobytes()
    got = (len(subset) // 32, hashlib.sha256(subset).hexdigest())
    if got != APPROVED:
        raise SystemExit(f"subset is {got}, approved {APPROVED}: nothing written")

    out.mkdir(parents=True, exist_ok=True)
    with open(dst, "xb") as f:
        f.write(subset)
    removed = np.flatnonzero(seen)
    pieces = np.bitwise_count(rec["occ"][removed])
    manifest = {
        "name": "gen5-ab-eval",
        "purpose": "frozen A/B evaluation set, unseen by both arms; Gen 4, arm A and arm B are all scored on it",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "created_by": {"script": "experiments/gen5-ab/eval/freeze_eval_subset.py", "sha256": sha256(__file__)},
        "source": {"path": SOURCE, "positions": len(rec), "sha256": SOURCE_SHA,
                   "provenance": "data/eval/holdout-audit.json: frozen-2024-05.bin (250,000 positions, sha256 "
                                 f"{audit['frozen_sha256']}) minus the {audit['overlap_positions']:,} positions found in "
                                 "the 26-file training corpus",
                   "holdout_audit_sha256": sha256(repo / "data/eval/holdout-audit.json")},
        "method": {"tool": "tools/audit_holdout.py", "tool_sha256": sha256(repo / "tools/audit_holdout.py"),
                   "tool_git_blob": git_blob(repo / "tools/audit_holdout.py"), "functions": "Holdout, scan (audit() not used)",
                   "key": audit["key"]},
        "pilot_scans": scans,
        "removed": {"positions": int(len(removed)), "indices_in_source": [int(i) for i in removed],
                    "piece_counts": {str(k): int(v) for k, v in zip(*np.unique(pieces, return_counts=True))}},
        "result": {"path": "experiments/gen5-ab/eval/eval-g5-ab.bin", "positions": got[0], "bytes": len(subset),
                   "sha256": got[1], "order": "source order, removed positions skipped", "approved": list(APPROVED)},
        "unseen_by": "both arms: the 26-file corpus (holdout audit) and the 100M pilot (this scan)",
        "note": "Gen 4 must be re-scored on this set; its published unseen loss 0.006507 was measured on the "
                "201,517-position source set.",
    }
    with open(man, "x") as f:
        json.dump(manifest, f, indent=1)
        f.write("\n")
    os.chmod(dst, 0o444)
    os.chmod(man, 0o444)
    print(f"frozen {dst}: {got[0]:,} positions, sha256 {got[1]}; removed {len(removed)} "
          f"(pilot rows {sum(s['overlapping_training_rows'] for s in scans.values())}); manifest {man} ({sha256(man)})")


if __name__ == "__main__":
    main()

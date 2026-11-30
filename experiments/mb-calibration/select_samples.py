#!/usr/bin/env python3
"""Select the fixed calibration sample for each proposed master-binpacks file.

usage: select_samples.py WORK_DIR OUT_DIR [N] [SEED]

Each file's audit sample (`mb-<file>.bin`, a systematic every-20th..28th-position sample across eight
evenly spaced 4 MiB ranges) is subsampled without replacement with a fixed seed. The selected records keep
the file's original labels, so the calibration compares exactly the labels a trainer would see.
Writes `calib-<file>.bin`, `calib-<file>.idx.npy` and `selection.json` (counts, indices, sha256).
"""
import hashlib
import json
import os
import sys

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
FILES = ["wrongIsRight_nodes5000pv2", "data_pv-2_diff-100_nodes-5000", "nodes5000pv2_UHO"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    work, out = sys.argv[1], sys.argv[2]
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 10000
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 20261129
    os.makedirs(out, exist_ok=True)
    info = {"n": n, "seed": seed, "files": {}}
    for name in FILES:
        src = os.path.join(work, f"mb-{name}.bin")
        rec = np.fromfile(src, dtype=RECORD)
        rng = np.random.default_rng(seed)
        idx = np.sort(rng.choice(len(rec), min(n, len(rec)), replace=False))
        dst = os.path.join(out, f"calib-{name}.bin")
        rec[idx].tofile(dst)
        np.save(os.path.join(out, f"calib-{name}.idx.npy"), idx)
        info["files"][name] = {"source": src, "source_records": int(len(rec)),
                               "source_sha256": sha256(src), "selected": int(len(idx)),
                               "output": dst, "output_sha256": sha256(dst)}
        print(f"{name}: {len(idx):,} of {len(rec):,} selected -> {dst}")
    with open(os.path.join(out, "selection.json"), "w") as f:
        json.dump(info, f, indent=1)


if __name__ == "__main__":
    main()

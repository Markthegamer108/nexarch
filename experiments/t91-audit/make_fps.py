#!/usr/bin/env python3
"""usage: make_fps.py OUT.npy SAMPLE.bin [SAMPLE.bin ...]

Writes the sorted unique fingerprints (tools/audit_holdout.py key) of the given Nexarch samples.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from fpstream import RECORD, fingerprint  # noqa: E402


def main():
    out = sys.argv[1]
    parts = [fingerprint(np.fromfile(p, dtype=RECORD)) for p in sys.argv[2:]]
    u = np.unique(np.concatenate(parts))
    np.save(out, u)
    print(f"{len(u):,} unique fingerprints from {sum(len(f) for f in parts):,} records -> {out}")


if __name__ == "__main__":
    main()

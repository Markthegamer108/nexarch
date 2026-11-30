#!/usr/bin/env python3
"""master-binpacks audit: cross-file containment of positions.

usage: contain_mb.py WORK_DIR RANGES_DIR CONVERTER OUT.json

Binpacks are delta-encoded, so each sampled range file is converted with binpack2nexarch (to /dev/stdout)
and streamed through a fingerprint matcher, one file at a time. The 13 files' samples together form the
fingerprint set, so one pass over each range file yields the whole matrix: for every pair (A, B), the share
of A's sampled records whose position occurs in B's sampled ranges, divided by B's coverage (the ranges are
8 x 4 MiB of B, i.e. coverage = 32 MiB / size). A value near 1 means A is, as far as the sample can tell,
contained in B. Positions are counted only at fullmove >= 16, so shared opening books do not masquerade as
containment. Read the values as an upper bound on cross-file duplication, not an exact count.
"""
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "t91-audit"))
import numpy as np  # noqa: E402

from fpstream import RECORD, fingerprint  # noqa: E402

W, RD, CONV, OUT = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
MIN_FM = 16
samples = {}
for p in sorted(glob.glob(os.path.join(W, "mb-*.bin"))):
    n = os.path.basename(p)[3:-4]
    r = np.fromfile(p, dtype=RECORD)
    samples[n] = fingerprint(r[r["fullmove"] >= MIN_FM])
allf = np.unique(np.concatenate(list(samples.values())))
pos = {n: np.searchsorted(allf, f) for n, f in samples.items()}
counts = {}
for p in sorted(glob.glob(os.path.join(RD, "*.binpack"))):
    n = os.path.basename(p)[:-8]
    conv = subprocess.run([CONV, p, "/dev/stdout", "filter=0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    rec = np.frombuffer(conv.stdout, dtype=RECORD)
    rec = rec[rec["fullmove"] >= MIN_FM]
    cnt = np.zeros(len(allf), np.int64)
    if len(rec):
        f = fingerprint(rec)
        i = np.searchsorted(allf, f)
        i[i == len(allf)] = 0
        hit = allf[i] == f
        cnt = np.bincount(i[hit], minlength=len(allf))
    counts[n] = cnt
    print(f"{n}: {len(rec):,} range records (fullmove >= {MIN_FM}), {int((cnt > 0).sum()):,} of "
          f"{len(allf):,} sample positions present", flush=True)
coverage = {n: os.path.getsize(os.path.join(RD, n + ".binpack")) / (8 * 4 * 1024 * 1024) for n in samples}
R = {"min_fullmove": MIN_FM, "coverage": {k: round(v, 3) for k, v in coverage.items()}, "containment": {}}
for a in samples:
    R["containment"][a] = {b: round(float(min((counts[b][pos[a]] > 0).mean() / coverage[b], 1.0)), 3)
                           for b in samples if b != a}
with open(OUT, "w") as f:
    json.dump(R, f, indent=1)
names = sorted(samples)
print("containment (share of A's sample found in B's ranges / B's coverage; 1.0 = contained)")
print("A".ljust(36) + "".join(b[:9].rjust(11) for b in names))
for a in names:
    print(a[:35].ljust(36) + "".join(str(R["containment"][a].get(b, "-")).rjust(11) for b in names))

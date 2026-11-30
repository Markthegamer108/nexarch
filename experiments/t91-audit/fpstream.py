#!/usr/bin/env python3
"""Stream 32-byte Nexarch records from stdin and match them against a fingerprint set.

usage: fpstream.py --fps FPS.npy --summary OUT.json [--save-every K --save OUT.bin] [--label NAME]

FPS.npy holds sorted unique uint64 fingerprints computed with the key of tools/audit_holdout.py
(piece placement + side to move). For every fingerprint the script counts the matching records in
the stream and accumulates the sum and sum of squares of their scores (as stored: White's view), so
the caller gets, per sampled position, its multiplicity in the stream and its mean label there.
Results go to OUT.npz next to OUT.json. With --save-every K it also writes every K-th record of the
stream to --save (a systematic sample of the stream). Nothing is written except those outputs.
"""
import argparse
import json
import sys
import time

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
U = np.uint64


def fingerprint(rec):
    """Same key as tools/audit_holdout.py fingerprint(): first 24 bytes (placement) + side to move."""
    words = np.ascontiguousarray(rec.view(np.uint8).reshape(len(rec), 32)[:, :24]).view("<u8").reshape(-1, 3)
    with np.errstate(over="ignore"):
        h = words[:, 0] ^ (words[:, 1] * U(0x9E3779B97F4A7C15))
        h ^= words[:, 2] * U(0xD6E8FEB86659FD93)
        h ^= rec["stm"].astype(np.uint64) * U(0xC2B2AE3D27D4EB4F)
        h ^= h >> U(31)
        h *= U(0xBF58476D1CE4E5B9)
        return h ^ (h >> U(27))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fps", required=True)
    ap.add_argument("--summary", required=True)
    ap.add_argument("--save-every", type=int, default=0)
    ap.add_argument("--save")
    ap.add_argument("--label", default="")
    a = ap.parse_args()
    ufp = np.load(a.fps)
    assert ufp.dtype == np.uint64 and np.all(ufp[1:] > ufp[:-1]), "fingerprints must be sorted and unique"
    n = len(ufp)
    cnt = np.zeros(n, np.int64)
    s1 = np.zeros(n)
    s2 = np.zeros(n)
    saved = open(a.save, "wb") if a.save and a.save_every else None
    total = matched = 0
    t0 = time.time()
    inp = sys.stdin.buffer
    pend = b""
    while True:
        data = inp.read((1 << 22) * 32)
        if not data:
            break
        if pend:
            data, pend = pend + data, b""
        r = len(data) % 32
        if r:
            data, pend = data[:-r], data[-r:]
        if not data:
            continue
        rec = np.frombuffer(data, dtype=RECORD)
        f = fingerprint(rec)
        idx = np.searchsorted(ufp, f)
        idx[idx == n] = 0
        hit = ufp[idx] == f
        hi = idx[hit]
        if len(hi):
            sc = rec["score"][hit].astype(np.float64)
            cnt += np.bincount(hi, minlength=n)
            s1 += np.bincount(hi, weights=sc, minlength=n)
            s2 += np.bincount(hi, weights=sc * sc, minlength=n)
            matched += len(hi)
        if saved:
            saved.write(rec[(-total) % a.save_every::a.save_every].tobytes())
        total += len(rec)
    if pend:
        raise SystemExit(f"{a.label}: stream ended with a partial record ({len(pend)} bytes)")
    if saved:
        saved.close()
    out_npz = a.summary[:-5] + ".npz" if a.summary.endswith(".json") else a.summary + ".npz"
    np.savez(out_npz, fps=ufp, count=cnt, sum=s1, sumsq=s2)
    summary = {"label": a.label, "records": int(total), "matched_records": int(matched),
               "sample_fps": int(n), "sample_fps_matched": int((cnt > 0).sum()),
               "seconds": round(time.time() - t0, 1), "npz": out_npz}
    with open(a.summary, "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()

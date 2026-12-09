#!/usr/bin/env python3
"""Scores networks on the on-distribution set made by make_ondist.py.

The target is Stockfish 19's expected score (W + D/2) at a fixed node count. Each network's quantized
evaluation is mapped through sigmoid(k * cp / 400) with its own best k, so the error measures how well the
network ranks and separates positions, independent of its centipawn scale; k itself is reported as the
scale. The paired difference against the first (reference) network comes with a 95% interval.

    ondist_score.py --set ondist-g4games --net g4:G4.nnue --net h1024:H.nnue --json out.json
"""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qdiag import PHASES, piece_counts, quantized_cp  # noqa: E402
from train import RECORD, SCALE  # noqa: E402  (qdiag put the trainer on the path)


def sq_err(cp, e, k):
    return (1.0 / (1.0 + np.exp(-k * cp / SCALE)) - e) ** 2


def best_k(cp, e):
    ks = np.arange(0.30, 6.00001, 0.01)
    ls = [float(np.mean(sq_err(cp, e, k))) for k in ks]
    i = int(np.argmin(ls))
    fine = np.arange(max(0.2, ks[i] - 0.01), ks[i] + 0.01001, 0.001)
    fl = [float(np.mean(sq_err(cp, e, k))) for k in fine]
    j = int(np.argmin(fl))
    return float(fine[j]), float(fl[j])


def spearman(a, b):
    ra = np.argsort(np.argsort(a)).astype(np.float64)
    rb = np.argsort(np.argsort(b)).astype(np.float64)
    return float(np.corrcoef(ra, rb)[0, 1])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True, help="path prefix of the .bin/.npz pair")
    ap.add_argument("--net", action="append", required=True, help="NAME:NNUE (first one is the reference)")
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    rec = np.fromfile(args.set + ".bin", dtype=RECORD)
    meta = np.load(args.set + ".npz")
    e, sf_cp, mate = meta["sf_e"], meta["sf_cp"].astype(np.float64), meta["mate"]
    pc = piece_counts(rec)
    nonmate = ~mate
    out, ref_err = [], None
    for spec in args.net:
        name, nnue = spec.split(":")
        cp, desc, hidden = quantized_cp(nnue, rec, 4096)
        cp = cp.astype(np.float64)
        k, m = best_k(cp, e)
        err = sq_err(cp, e, k)
        r = {"name": name, "features": desc, "hidden": hidden, "positions": int(len(rec)),
             "best_k": round(k, 3), "mse_at_best_k": round(m, 6),
             "mse_at_k1": round(float(np.mean(sq_err(cp, e, 1.0))), 6),
             "spearman_vs_sf_cp": round(spearman(cp[nonmate], sf_cp[nonmate]), 4), "phases": {}}
        if ref_err is None:
            ref_err = err
        else:
            d = err - ref_err
            half = 1.96 * float(np.std(d)) / np.sqrt(len(d))
            r["mse_minus_ref"] = round(float(np.mean(d)), 7)
            r["mse_minus_ref_95"] = [round(float(np.mean(d)) - half, 7), round(float(np.mean(d)) + half, 7)]
        for ph, lo, hi in PHASES:
            mk = (pc >= lo) & (pc <= hi)
            r["phases"][ph] = {"n": int(mk.sum()), "mse_at_best_k": round(float(np.mean(err[mk])), 6),
                               "best_k": round(best_k(cp[mk], e[mk])[0], 3) if mk.sum() > 100 else None}
        out.append(r)
        print(json.dumps(r), flush=True)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"set": args.set, "nets": out}, fh, indent=1)


if __name__ == "__main__":
    main()

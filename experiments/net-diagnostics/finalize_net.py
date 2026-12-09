#!/usr/bin/env python3
"""Exports a trained checkpoint with the quantization offset removed (per output bucket) and an optional
output scale.

The mean difference between the engine's integer evaluation and the float model is estimated on a sample
of training-data positions (not on the frozen or on-distribution validation sets) and cancelled through
each bucket's output bias. --scale multiplies the output layer before quantization (for matching Gen 4's
centipawn scale).

    finalize_net.py --pt run.pt --sample a.bin --sample b.bin --out run-final.nnue [--scale 0.96]
"""
import argparse
import os
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from qdiag import float_cp, quantized_cp  # noqa: E402
from train import QA, QB, RECORD, SCALE, export_v2, model_from_state, out_buckets, quantize  # noqa: E402


def sample(paths, per_file, seed):
    rng = np.random.default_rng(seed)
    parts = []
    for p in paths:
        m = np.memmap(p, dtype=RECORD, mode="r")
        start = int(rng.integers(0, max(1, len(m) - per_file)))
        parts.append(np.array(m[start:start + per_file]))
    return np.concatenate(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pt", required=True)
    ap.add_argument("--sample", action="append", required=True, help="training .bin file(s) to estimate the offset")
    ap.add_argument("--per-file", type=int, default=40000)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    torch.set_num_threads(2)
    model = model_from_state(torch.load(args.pt, map_location="cpu"))
    if not model.fs.v2:
        raise SystemExit("expected a v2 checkpoint (output buckets)")
    with torch.no_grad():
        model.out.weight.mul_(args.scale)
        model.out.bias.mul_(args.scale)
    ft_w, ft_b, out_w, out_b = quantize(model)
    tmp = args.out + ".tmp.nnue"
    export_v2(tmp, model.hidden, model.fs, ft_w, ft_b, out_w, out_b)
    rec = sample(args.sample, args.per_file, args.seed)
    q, _, _ = quantized_cp(tmp, rec, 4096)
    torch.save(model.state_dict(), args.out + ".tmp.pt")
    f = float_cp(args.out + ".tmp.pt", rec, 4096)
    bk = out_buckets(rec, model.fs).astype(np.int64)
    out_b = np.array(out_b, np.int64)
    for b in range(model.fs.output_buckets):
        m = bk == b
        if m.sum() < 500:
            print(f"bucket {b}: {int(m.sum())} positions, offset left unchanged")
            continue
        err = float(np.mean(q[m] - f[m]))
        delta = int(round(err * QA * QB / SCALE))
        print(f"bucket {b}: {int(m.sum()):7d} positions, mean quant error {err:+.2f} cp, out_b {out_b[b]} -> {out_b[b] - delta}")
        out_b[b] -= delta
    export_v2(args.out, model.hidden, model.fs, ft_w, ft_b, out_w, out_b)
    os.remove(tmp)
    os.remove(args.out + ".tmp.pt")


if __name__ == "__main__":
    main()

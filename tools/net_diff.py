#!/usr/bin/env python3
"""Compare two NXNN checkpoint/.nnue nets on the same positions, and inspect a v4 threat branch.

The question this answers for a v4 run is: *did the branch learn anything the search can use?* A branch that is
still at its seeded state evaluates exactly like the base net, so `mean |diff|` near 0 means the branch is dead and
a fixed-node match would only measure noise. Large diffs mean the branch changed the evaluation, which is the
precondition for a gain (not a guarantee of one).
"""
import argparse
import os
import sys

import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trainer"))
import train as T


def load(path):
    model = T.model_from_state(torch.load(path, map_location="cpu"))
    model.eval()
    return model


def branch_stats(model):
    if model.fs.block_kind == T.FeatureSet.BLOCK_NONE:
        return None
    w = model.out.weight.detach()[0]
    piece, block = w[:2 * model.hidden], w[2 * model.hidden:]
    rows = model.block_ft.weight.detach()
    live = rows[:model.fs.block_inputs]
    off = block.abs() > 0
    return {
        "output cols non-zero": f"{int(off.sum())}/{len(block)}",
        "branch |out| mean": f"{float(block.abs().mean()):.5f}",
        "piece |out| mean": f"{float(piece.abs().mean()):.5f}",
        "branch / piece": f"{float(block.abs().mean() / piece.abs().mean()):.4f}",
        "branch row norm mean": f"{float(live.norm(dim=1).mean()):.5f}",
        "branch row norm max": f"{float(live.norm(dim=1).max()):.5f}",
        "rows alive (>1e-6)": f"{int((live.abs().sum(1) > 1e-6).sum())}/{live.shape[0]}",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--a", required=True, help="candidate .pt")
    ap.add_argument("--b", required=True, help="baseline .pt (usually Gen 5 ab-B)")
    ap.add_argument("--fens", default="openings/uho-8mvs.epd", help="EPD/FEN file")
    ap.add_argument("--count", type=int, default=300)
    args = ap.parse_args()

    fens = []
    with open(args.fens) as fh:
        for line in fh:
            line = line.split(";")[0].strip()
            if not line or line.startswith("#"):
                continue
            fens.append(line)
            if len(fens) >= args.count:
                break
    if not fens:
        raise SystemExit(f"no fens in {args.fens}")

    a, b = load(args.a), load(args.b)
    for name, model in (("a", a), ("b", b)):
        if name == "a":
            stats = branch_stats(model)
            print(f"branch stats ({os.path.basename(args.a)}):")
            if stats is None:
                print("  no branch")
            for k, v in stats.items():
                print(f"  {k:24s} {v}")

    diffs = []
    for fen in fens:
        va, vb = T.float_eval(a, fen), T.float_eval(b, fen)
        diffs.append(va - vb)
    n = len(diffs)
    mean = sum(diffs) / n
    mean_abs = sum(abs(d) for d in diffs) / n
    mx = max(abs(d) for d in diffs)
    print(f"\npositions: {n}")
    print(f"mean diff (a-b): {mean:+.2f} cp")
    print(f"mean |diff|    : {mean_abs:.2f} cp")
    print(f"max  |diff|    : {mx:.2f} cp")
    moved = sum(1 for d in diffs if abs(d) >= 5)
    print(f"|diff| >= 5cp  : {moved}/{n}")
    print("\nVERDICT:", "branch is DEAD (identical to baseline)" if mean_abs < 0.5
          else "branch changes the evaluation")


if __name__ == "__main__":
    main()

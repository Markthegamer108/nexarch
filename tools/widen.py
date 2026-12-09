#!/usr/bin/env python3
"""Widen a trained checkpoint (NXNN v1 or v2) to more hidden neurons.

New neurons get small random input weights, zero bias and ZERO output weights in every output bucket, so the
widened network computes exactly the same function (float and quantized) until training moves them.
"""
import argparse
import os
import sys

import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trainer"))
from train import NNUE, FeatureSet, export, quantize, self_check


def widen(state, hidden, seed=0, std=0.05):
    old = state["ft_bias"].shape[0]
    if hidden < old or hidden % 16:
        raise SystemExit(f"--hidden must be a multiple of 16 and at least the current {old}")
    rows = state["ft.weight"].shape[0]  # inputs + the zero padding row (last)
    pad = rows - 1
    buckets = state["out.weight"].shape[0]
    g = torch.Generator().manual_seed(seed)
    ft = torch.zeros(rows, hidden)
    ft[:, :old] = state["ft.weight"]
    ft[:pad, old:] = torch.randn(pad, hidden - old, generator=g) * std
    bias = torch.zeros(hidden)
    bias[:old] = state["ft_bias"]
    out = torch.zeros(buckets, 2 * hidden)
    out[:, :old] = state["out.weight"][:, :old]
    out[:, hidden:hidden + old] = state["out.weight"][:, old:]
    new = {"ft.weight": ft, "ft_bias": bias, "out.weight": out, "out.bias": state["out.bias"].clone()}
    for key in ("nnue_config", "nnue_layout"):  # v2 configuration buffers
        if key in state:
            new[key] = state[key].clone()
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help="trained .pt checkpoint (e.g. nets/nexarch-g2.pt)")
    ap.add_argument("--hidden", type=int, required=True)
    ap.add_argument("--out", help="widened .pt checkpoint, for train.py --resume or --init-from")
    ap.add_argument("--nnue", help="also export the widened network for the engine")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if not args.out and not args.nnue:
        ap.error("give --out and/or --nnue")
    state = torch.load(args.src, map_location="cpu")
    old = state["ft_bias"].shape[0]
    new = widen(state, args.hidden, args.seed)
    del state
    model = NNUE(args.hidden, FeatureSet.from_state(new))
    model.load_state_dict(new)
    del new
    if args.out:
        torch.save(model.state_dict(), args.out)
        print(f"widened {args.src}: {old} -> {args.hidden} neurons -> {args.out}", flush=True)
    else:
        print(f"widened {args.src}: {old} -> {args.hidden} neurons", flush=True)
    if args.nnue:
        if model.fs.v2:
            q = quantize(model)
            export(model, args.nnue, q)
            self_check(model, q)
        else:
            export(model, args.nnue)


if __name__ == "__main__":
    main()

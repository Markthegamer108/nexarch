#!/usr/bin/env python3
"""Turn an NXNN v1 network into an NXNN v2 one (docs/nnue-v2.md) by copying it into every bucket.

  --from NET.pt    float checkpoint: the trainer's warm start (train.py --init-from does the same before
                   training). Writes --out (a v2 .pt) and/or --nnue (exported, with the quantized self-check).
  --from NET.nnue  quantized network: copies the integer weights, so without --mirror the result evaluates
                   exactly like the input. --hidden pads with zero neurons (for speed tests).

Without --mirror, every input bucket holds the same weights and every output bucket the same output layer, so the
v2 network computes exactly the v1 function. With --mirror the features of a side whose king is on files e-h are
flipped left-right, which v1 weights were not trained for, so the evaluation changes for those sides; --flip copies
the v1 weights mirrored left-right instead, which moves the exact half to the sides whose king is on files e-h.
"""
import argparse
import os
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trainer"))
from train import NNUE, FeatureSet, export, export_v2, flip_files, quantize, read_nnue, self_check, warm_start


def convert_quantized(src, dst, fs, hidden, flip=False):
    h, src_fs, ft_w, ft_b, out_w, out_b, block_w, block_b = read_nnue(src)
    if src_fs.block_kind != FeatureSet.BLOCK_NONE:
        raise SystemExit(f"{src} is an NXNN v3/v4 network; this converter only handles v1")
    if src_fs.v2:
        raise SystemExit(f"{src} is already an NXNN v2 network")
    if flip:
        ft_w = flip_files(ft_w)
    hidden = hidden or h
    if hidden < h or hidden % 16:
        raise SystemExit(f"--hidden must be a multiple of 16 and at least {h}")
    ft = np.zeros((fs.inputs, hidden), np.int16)
    for b in range(fs.input_buckets):
        ft[b * 768:(b + 1) * 768, :h] = ft_w
    bias = np.zeros(hidden, np.int16)
    bias[:h] = ft_b
    out = np.zeros((fs.output_buckets, 2 * hidden), np.int16)
    out[:, :h] = out_w[0, :h]
    out[:, hidden:hidden + h] = out_w[0, h:]
    if np.abs(out).max() > 127:
        raise SystemExit("output weights beyond +-127 do not fit the v2 format's AVX2 path")
    export_v2(dst, hidden, fs, ft, bias, out, np.repeat(out_b.astype(np.int64), fs.output_buckets))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="src", required=True, help="v1 .pt checkpoint or v1 .nnue network")
    ap.add_argument("--out", help="v2 output: .pt for a checkpoint source, .nnue for a network source")
    ap.add_argument("--nnue", help="also export the warm-started checkpoint (checkpoint source only)")
    ap.add_argument("--input-buckets", type=int, default=16, choices=[1, 16])
    ap.add_argument("--mirror", action="store_true")
    ap.add_argument("--output-buckets", type=int, default=8, choices=[1, 8])
    ap.add_argument("--hidden", type=int, default=0, help="zero-pad to this many neurons (.nnue source only)")
    ap.add_argument("--flip", action="store_true", help="with --mirror: copy the v1 weights mirrored left-right")
    args = ap.parse_args()
    fs = FeatureSet(args.input_buckets, args.output_buckets, args.mirror)
    if not fs.v2:
        ap.error("1 input bucket, 1 output bucket and no mirroring is the v1 format")
    if args.flip and not args.mirror:
        ap.error("--flip needs --mirror")
    if args.src.endswith(".nnue"):
        if not args.out or args.nnue:
            ap.error("a .nnue source needs --out OUT.nnue (and no --nnue)")
        convert_quantized(args.src, args.out, fs, args.hidden, args.flip)
        return
    if args.hidden:
        ap.error("--hidden only applies to .nnue sources; use tools/widen.py for checkpoints")
    if not args.out and not args.nnue:
        ap.error("give --out and/or --nnue")
    state = torch.load(args.src, map_location="cpu")
    model = NNUE(int(state["ft_bias"].shape[0]), fs)
    print(f"warm start from {args.src}: {warm_start(model, state, args.flip)}", flush=True)
    if args.out:
        torch.save(model.state_dict(), args.out)
        print(f"wrote {args.out} ({fs.describe()}, hidden {model.hidden})", flush=True)
    if args.nnue:
        q = quantize(model)
        export(model, args.nnue, q)
        self_check(model, q)


if __name__ == "__main__":
    main()

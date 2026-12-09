#!/usr/bin/env python3
import argparse
import os
import sys

import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trainer"))
from train import export, model_from_state, quantize, self_check


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pt", required=True, help=".pt state dict written by trainer/train.py (NXNN v1 or v2)")
    ap.add_argument("--nnue", required=True, help="output .nnue file")
    args = ap.parse_args()
    state = torch.load(args.pt, map_location="cpu")
    model = model_from_state(state)
    model.eval()
    if model.fs.v2:
        q = quantize(model)
        export(model, args.nnue, q)
        self_check(model, q)
    else:
        export(model, args.nnue)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check that the trainer and the engine agree on a network, or compare two networks in the engine.

Positions come from --data (datagen .bin records, sampled evenly) and --fens (FEN/EPD files, sampled evenly to
--fens-count). Every FEN gets halfmove clock 0, so the engine's `eval` prints the raw network output.

  --pt NET.pt     trainer side: the exported --nnue must equal quantize(NET.pt); the trainer's integer evaluation
                  (quantized_eval) must equal the engine's `eval`; for --data records, the batch decoder used in
                  training (decode, out_buckets) must give the same features and output bucket as fen_features.
  --against B     engine side: evaluates every position with --nnue and with B and reports the differences.
"""
import argparse
import os
import subprocess
import sys

import numpy as np
import torch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "trainer"))
from train import (RECORD, decode, decode_threats, fen_bucket, fen_features, fen_pieces, fen_threats, float_eval, model_from_state, out_buckets,
                   quantize, quantized_eval, read_nnue, FeatureSet)

PIECES = "PNBRQKpnbrqk"


def record_fen(r):
    occ, pcs = int(r["occ"]), r["pcs"]
    board, k = [None] * 64, 0
    for sq in range(64):
        if occ >> sq & 1:
            board[sq] = PIECES[(int(pcs[k // 2]) >> ((k & 1) * 4)) & 15]
            k += 1
    rows = []
    for rank in range(7, -1, -1):
        row, empty = "", 0
        for file in range(8):
            p = board[rank * 8 + file]
            if p is None:
                empty += 1
                continue
            row += (str(empty) if empty else "") + p
            empty = 0
        rows.append(row + (str(empty) if empty else ""))
    return "/".join(rows) + (" w" if int(r["stm"]) == 0 else " b") + " - - 0 1"


def clean_fen(line):
    parts = line.split(";")[0].split()
    if len(parts) < 4:
        return None
    return " ".join(parts[:4]) + " 0 1"


def even_sample(n, k):
    return sorted(set(np.linspace(0, n - 1, num=min(k, n)).astype(int).tolist())) if n else []


def engine_evals(engine, net, fens):
    cmds = [f"setoption name EvalFile value {net}"]
    for fen in fens:
        cmds += [f"position fen {fen}", "eval"]
    out = subprocess.run([engine], input="\n".join(cmds + ["quit"]) + "\n", capture_output=True, text=True,
                         timeout=600).stdout
    lines = out.splitlines()
    if not any("loaded network" in line for line in lines):
        raise SystemExit(f"engine could not load {net}:\n{out[-2000:]}")
    vals = [int(line.split()[1]) for line in lines if line.startswith("eval: ")]
    if len(vals) != len(fens):
        raise SystemExit(f"engine returned {len(vals)} evaluations for {len(fens)} positions")
    return vals


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--nnue", required=True)
    ap.add_argument("--pt", help="checkpoint the --nnue was exported from")
    ap.add_argument("--against", help="second .nnue to compare engine evaluations with")
    ap.add_argument("--data", nargs="*", default=[], help="datagen .bin files")
    ap.add_argument("--count", type=int, default=200, help="records per --data file")
    ap.add_argument("--fens", nargs="*", default=[], help="FEN/EPD files")
    ap.add_argument("--fens-count", type=int, default=0, help="positions per --fens file (0 = all)")
    args = ap.parse_args()

    fens, records = [], []
    for path in args.data:
        rec = np.fromfile(path, dtype=RECORD)
        picked = rec[even_sample(len(rec), args.count)]
        records.append(picked)
        fens += [record_fen(r) for r in picked]
    for path in args.fens:
        lines = [f for f in (clean_fen(x) for x in open(path)) if f]
        fens += [lines[i] for i in (even_sample(len(lines), args.fens_count) if args.fens_count else range(len(lines)))]
    if not fens:
        raise SystemExit("no positions: give --data and/or --fens")
    print(f"{len(fens)} positions", flush=True)

    ok = True
    mine = engine_evals(args.engine, args.nnue, fens)
    if args.pt:
        model = model_from_state(torch.load(args.pt, map_location="cpu"))
        model.eval()
        fs = model.fs
        q = quantize(model)
        if fs.block_kind != FeatureSet.BLOCK_NONE:
            hidden, file_fs, ft_w, ft_b, out_w, out_b, block_w, block_b = read_nnue(args.nnue)
            want = [q[0], q[1], q[2], q[3], np.asarray(q[4]).reshape(fs.output_buckets, -1), np.asarray(q[5]).reshape(-1)]
            got = [ft_w, ft_b, block_w, block_b, out_w, out_b]
        else:
            hidden, file_fs, *arrays = read_nnue(args.nnue)
            want = [q[0], q[1], np.asarray(q[2]).reshape(fs.output_buckets, -1), np.asarray(q[3]).reshape(-1)]
            got = arrays
        same_file = (hidden == model.hidden and file_fs.key() == fs.key() and
                     all(np.array_equal(a, b) for a, b in zip(got, want)))
        ok &= same_file
        print(f"{fs.describe()}, hidden {model.hidden}: exported file equals quantize(checkpoint): "
              f"{'yes' if same_file else 'NO'}")
        bad = checked = 0
        bad_thr = 0
        for rec in records:
            us, them = decode(rec, fs=fs)
            if fs.block_kind != FeatureSet.BLOCK_NONE:
                us_thr, them_thr = decode_threats(rec, fs=fs)
            bk = out_buckets(rec, fs)
            for i, r in enumerate(rec):
                fen = record_fen(r)
                u, t = fen_features(fen, fs)
                same = (sorted(x for x in us[i] if x != fs.inputs) == sorted(u) and
                        sorted(x for x in them[i] if x != fs.inputs) == sorted(t) and
                        (bk is None or int(bk[i]) == fen_bucket(fen, fs)))
                bad += not same
                if fs.block_kind != FeatureSet.BLOCK_NONE:
                    fu, ft = fen_threats(fen, fs)
                    bad_thr += (sorted(int(x) for x in us_thr[i] if x != fs.block_inputs) != sorted(fu) or
                                sorted(int(x) for x in them_thr[i] if x != fs.block_inputs) != sorted(ft))
                checked += 1
        ok &= bad == 0
        if checked:
            print(f"training decoder vs fen_features: {checked - bad}/{checked} records give identical features "
                  f"and output bucket")
            if fs.block_kind != FeatureSet.BLOCK_NONE:
                ok &= bad_thr == 0
                print(f"training threat decoder vs fen_threats: {checked - bad_thr}/{checked} records give "
                      f"identical threat features")
        trainer = [quantized_eval(q, fen, fs) for fen in fens]
        diff = np.abs(np.array(trainer) - np.array(mine))
        ok &= int(diff.max()) == 0
        print(f"trainer quantized eval vs engine eval: {int((diff == 0).sum())}/{len(fens)} exact, "
              f"max |diff| {int(diff.max())} cp")
        fl = np.array([float_eval(model, fen) for fen in fens])
        fd = np.abs(fl - np.array(trainer))
        print(f"float vs quantized: mean |diff| {fd.mean():.2f} cp, max {fd.max():.2f} cp")
        buckets = np.bincount([fen_bucket(fen, fs) for fen in fens], minlength=fs.output_buckets)
        print(f"positions per output bucket: {buckets.tolist()}")
        if fs.input_buckets > 1 or fs.mirror:
            used, flipped = np.zeros(fs.input_buckets, int), 0
            for fen in fens:
                _, pieces = fen_pieces(fen)
                for color, ptype, sq in pieces:
                    if ptype == 5:
                        x = (56 if color else 0) ^ (7 if fs.mirror and sq % 8 >= 4 else 0)
                        used[fs.layout[sq ^ x]] += 1
                        flipped += (x & 7) != 0
            print(f"king perspectives per input bucket: {used.tolist()}; mirrored perspectives: {flipped}/{2 * len(fens)}")
    if args.against:
        other = engine_evals(args.engine, args.against, fens)
        d = np.abs(np.array(mine) - np.array(other))
        print(f"engine {os.path.basename(args.nnue)} vs {os.path.basename(args.against)}: mean |diff| {d.mean():.2f} cp, "
              f"median {np.median(d):.0f} cp, max {int(d.max())} cp, identical {int((d == 0).sum())}/{len(d)}, "
              f"> 20 cp {100 * (d > 20).mean():.1f}%")
    if args.pt:
        print("parity: " + ("PASS" if ok else "FAIL"))
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()

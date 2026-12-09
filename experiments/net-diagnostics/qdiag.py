#!/usr/bin/env python3
"""Float vs quantized loss, quantization error and evaluation scale of NXNN networks.

For every network it scores the frozen .bin set twice: with the float .pt model (as tools/eval_net.py
does) and with the engine's exact integer arithmetic on the exported .nnue. It reports both losses,
by phase, the quantization error, the logistic scale k that minimises the loss (k = 1 means the
network's centipawns already match the target's sigmoid(cp/400)), and the slope of each network's
quantized evaluation against the reference network's.

    qdiag.py --eval eval.bin --net g4:G4.pt:G4.nnue --net h1024:H.pt:H.nnue --json out.json

The first --net is the reference for the slope.
"""
import argparse
import json
import sys

import numpy as np
import torch
import torch.nn.functional as F

sys.path.insert(0, "/home/mark/projects/trident-nnue/trainer")
from train import QA, QB, RECORD, SCALE, decode, model_from_state, out_buckets, read_nnue, targets  # noqa: E402

PHASES = (("opening", 26, 64), ("middlegame", 11, 25), ("endgame", 0, 10))


def piece_counts(rec):
    occ = np.ascontiguousarray(rec["occ"]).view(np.uint8).reshape(len(rec), 8)
    return np.unpackbits(occ, axis=1).sum(1)


def trunc_div(a, b):
    return np.where(a >= 0, a // b, -((-a) // b))


def quantized_cp(path, rec, batch):
    """The engine's integer evaluation (side to move, centipawns) of every record."""
    hidden, fs, ft_w, ft_b, out_w, out_b, block_w, block_b = read_nnue(path)
    if block_w is not None:
        raise SystemExit(f"{path}: block networks are not supported here")
    us, them = decode(rec, fs=fs)
    bk = out_buckets(rec, fs)
    w = torch.zeros((fs.inputs + 1, hidden), dtype=torch.float64)
    w[: fs.inputs] = torch.from_numpy(ft_w.astype(np.float64))
    b = torch.from_numpy(ft_b.astype(np.float64))
    ow = torch.from_numpy(out_w.astype(np.float64))
    ob = out_b.astype(np.int64)
    n = len(rec)
    cp = np.empty(n, np.int64)
    for s in range(0, n, batch):
        e = min(n, s + batch)
        u = torch.from_numpy(us[s:e].astype(np.int64))
        t = torch.from_numpy(them[s:e].astype(np.int64))
        # Sums of int16 weights and of x*x*w terms stay far below 2^53, so float64 is exact here.
        x = (F.embedding_bag(u, w, mode="sum", padding_idx=fs.inputs) + b).clamp(0, QA)
        y = (F.embedding_bag(t, w, mode="sum", padding_idx=fs.inputs) + b).clamp(0, QA)
        bucket = np.zeros(e - s, np.int64) if bk is None else bk[s:e].astype(np.int64)
        wb = ow[torch.from_numpy(bucket)]
        total = ((x * x * wb[:, :hidden]).sum(1) + (y * y * wb[:, hidden:]).sum(1)).round().to(torch.int64).numpy()
        cp[s:e] = trunc_div((trunc_div(total, QA) + ob[bucket]) * SCALE, QA * QB)
    return cp, fs.describe(), hidden


def float_cp(path, rec, batch):
    model = model_from_state(torch.load(path, map_location="cpu"))
    model.eval()
    us, them = decode(rec, fs=model.fs)
    bk = out_buckets(rec, model.fs)
    n = len(rec)
    out = np.empty(n, np.float64)
    with torch.no_grad():
        for s in range(0, n, batch):
            e = min(n, s + batch)
            u = torch.from_numpy(us[s:e].astype(np.int64))
            t = torch.from_numpy(them[s:e].astype(np.int64))
            bb = None if bk is None else torch.from_numpy(bk[s:e].astype(np.int64))
            out[s:e] = model(u, t, bb).double().numpy() * SCALE
    return out


def loss(cp, y, k=1.0):
    return float(np.mean((1.0 / (1.0 + np.exp(-k * cp / SCALE)) - y) ** 2))


def best_k(cp, y):
    ks = np.arange(0.50, 1.60001, 0.01)
    ls = [loss(cp, y, k) for k in ks]
    i = int(np.argmin(ls))
    lo = max(ks[i] - 0.01, 0.4)
    fine = np.arange(lo, ks[i] + 0.01001, 0.001)
    fl = [loss(cp, y, k) for k in fine]
    j = int(np.argmin(fl))
    return float(fine[j]), float(fl[j])


def slope_through_origin(ref, x, cap=800):
    m = (np.abs(ref) <= cap) & (np.abs(x) <= cap)
    return float(np.sum(ref[m] * x[m]) / np.sum(ref[m] * ref[m])), int(m.sum())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eval", required=True)
    ap.add_argument("--net", action="append", required=True, help="NAME:PT:NNUE (first one is the reference)")
    ap.add_argument("--wdl", type=float, default=0.4)
    ap.add_argument("--batch", type=int, default=4096)
    ap.add_argument("--json", default="")
    args = ap.parse_args()
    torch.set_num_threads(2)
    rec = np.memmap(args.eval, dtype=RECORD, mode="r")
    y = targets(rec, args.wdl).astype(np.float64)
    pc = piece_counts(rec)
    stm = rec["stm"].astype(np.int64)
    label = rec["score"].astype(np.int64) * (1 - 2 * stm)
    results, ref_q = [], None
    for spec in args.net:
        name, pt, nnue = spec.split(":")
        q, desc, hidden = quantized_cp(nnue, rec, args.batch)
        f = float_cp(pt, rec, args.batch)
        if ref_q is None:
            ref_q = q.astype(np.float64)
        err = q - f
        kq, lq_k = best_k(q.astype(np.float64), y)
        kf, lf_k = best_k(f, y)
        slope_ref, n_ref = slope_through_origin(ref_q, q.astype(np.float64))
        slope_label, n_label = slope_through_origin(label.astype(np.float64), q.astype(np.float64))
        r = {
            "name": name, "features": desc, "hidden": hidden,
            "loss_float": round(loss(f, y), 6), "loss_quant": round(loss(q.astype(np.float64), y), 6),
            "quant_err_mean_abs_cp": round(float(np.mean(np.abs(err))), 2),
            "quant_err_p99_abs_cp": round(float(np.percentile(np.abs(err), 99)), 1),
            "quant_err_mean_cp": round(float(np.mean(err)), 2),
            "best_k_quant": round(kq, 3), "loss_quant_at_best_k": round(lq_k, 6),
            "best_k_float": round(kf, 3), "loss_float_at_best_k": round(lf_k, 6),
            "slope_vs_ref": round(slope_ref, 4), "slope_vs_ref_n": n_ref,
            "slope_vs_label": round(slope_label, 4), "slope_vs_label_n": n_label,
            "mean_abs_cp_quant": round(float(np.mean(np.abs(q))), 1),
            "phases": {},
        }
        for ph, lo, hi in PHASES:
            m = (pc >= lo) & (pc <= hi)
            r["phases"][ph] = {
                "n": int(m.sum()),
                "loss_float": round(loss(f[m], y[m]), 6),
                "loss_quant": round(loss(q[m].astype(np.float64), y[m]), 6),
                "best_k_quant": round(best_k(q[m].astype(np.float64), y[m])[0], 3),
            }
        results.append(r)
        print(json.dumps(r), flush=True)
    if args.json:
        with open(args.json, "w") as fh:
            json.dump({"eval": args.eval, "positions": int(len(rec)), "wdl": args.wdl, "nets": results}, fh, indent=1)


if __name__ == "__main__":
    main()

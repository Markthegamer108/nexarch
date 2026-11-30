#!/usr/bin/env python3
"""Compare master-binpacks labels with Stockfish 19 at 20k nodes, and build per-file calibrations.

usage: analyze_calibration.py CALIB_DIR OUT_JSON [T80_META] [T80_CALIBRATION]

For each `calib-<file>.sf19.meta.npz` written by tools/grade.py this reads `key` (the original record,
including the file's own label) and `raw` (Stockfish 19's score from the side to move, mates as +/-30000)
and reports:
  * correlation (Pearson/Spearman), MAE, median |difference|, mean signed difference, OLS slope;
  * sign agreement and reversals at |label| >= 30/50/100/300;
  * large disagreements (|difference| > 100/300/600) and near-zero-vs-decisive cases;
  * mate handling: positions where SF19 reports mate, and positions with |label| >= 1000;
  * the same metrics by game phase (piece count, fullmove) and by label range;
  * a calibration table (105 points, `x_cp_stm` -> `p_stm`) in the format tools/rescale_scores.py reads;
  * a Brier score against the actual game result for the label's implied probability, SF19's, and the
    fitted calibration.
The T80 calibration sample is analysed with the same code as a reference row; its stored calibration file is
only compared with the builder's output (method check), never applied to the master-binpacks files.
"""
import hashlib
import json
import math
import os
import sys

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
MATE = 30000
MISSING = -32768
SCALE = 400.0
P_MAX = 0.999
FILES = ["wrongIsRight_nodes5000pv2", "data_pv-2_diff-100_nodes-5000", "nodes5000pv2_UHO"]
PIECES = [(30, 32), (26, 29), (20, 25), (13, 19), (7, 12), (2, 6)]
PLIES = [(1, 10), (11, 20), (21, 40), (41, 60), (61, 100), (101, 10**6)]
RANGES = [(-10**9, -600), (-600, -300), (-300, -100), (-100, -30), (-30, 30), (30, 100), (100, 300),
          (300, 600), (600, 10**9)]


def f2(x):
    return None if x is None else float(round(float(x), 4))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def win_prob(raw):
    raw = np.asarray(raw, np.float64)
    p = 1.0 / (1.0 + np.exp(-np.clip(raw, -20000, 20000) / SCALE))
    p = np.where(raw >= MATE, P_MAX, p)
    p = np.where(raw <= -MATE, 1 - P_MAX, p)
    return p


def load(meta_path):
    z = np.load(meta_path, allow_pickle=True)
    key, raw = z["key"], z["raw"].reshape(-1).astype(np.int64)
    keep = raw != MISSING
    key, raw = key[keep], raw[keep]
    x = key["score"].astype(np.int64) * np.where(key["stm"] == 0, 1, -1)  # label, side to move
    return key, x, raw


def base_metrics(x, y):
    nonmate = np.abs(y) < MATE
    xn, yn = x[nonmate], y[nonmate]
    out = {"n": int(len(x)), "n_mate": int((~nonmate).sum())}
    if len(xn) < 10:
        return out
    out.update({
        "pearson": f2(np.corrcoef(xn, yn)[0, 1]),
        "spearman": f2(np.corrcoef(np.argsort(np.argsort(xn)), np.argsort(np.argsort(yn)))[0, 1]),
        "mae": f2(np.abs(yn - xn).mean()),
        "median_abs": f2(np.median(np.abs(yn - xn))),
        "mean_signed_y_minus_x": f2((yn - xn).mean()),
        "ols_slope_y_on_x_abs_le_2000": None,
    })
    m = np.abs(xn) <= 2000
    if m.sum() > 10:
        out["ols_slope_y_on_x_abs_le_2000"] = f2(np.polyfit(xn[m], yn[m], 1)[0])
    for t in (30, 50, 100, 300):
        m = (np.abs(x) >= t) & (np.abs(y) >= t)
        out[f"sign_agree_both_ge{t}"] = f2((np.sign(x[m]) == np.sign(y[m])).mean()) if m.any() else None
        out[f"n_both_ge{t}"] = int(m.sum())
    out["large_diff_gt_100"] = f2((np.abs(yn - xn) > 100).mean())
    out["large_diff_gt_300"] = f2((np.abs(yn - xn) > 300).mean())
    out["large_diff_gt_600"] = f2((np.abs(yn - xn) > 600).mean())
    out["label_near0_sf_decisive"] = f2(((np.abs(x) <= 50) & (np.abs(y) >= 300)).mean())
    out["label_decisive_sf_near0"] = f2(((np.abs(x) >= 300) & (np.abs(y) <= 50)).mean())
    # mate handling
    mate = np.abs(y) >= MATE
    if mate.any():
        out["mate_positions"] = int(mate.sum())
        out["mate_label_sign_agrees"] = f2((np.sign(x[mate]) == np.sign(y[mate])).mean())
        out["mate_label_abs_ge_1000"] = f2((np.abs(x[mate]) >= 1000).mean())
        out["mate_label_abs_le_50"] = f2((np.abs(x[mate]) <= 50).mean())
        out["mate_label_median_abs"] = f2(np.median(np.abs(x[mate])))
    big = np.abs(x) >= 1000
    if big.any():
        out["label_ge_1000"] = int(big.sum())
        out["label_ge_1000_sf_mate"] = f2((np.abs(y[big]) >= MATE).mean())
        out["label_ge_1000_sf_ge_1000"] = f2((np.abs(y[big]) >= 1000).mean())
    return out


def by_group(key, x, y, edges, field):
    out = {}
    for lo, hi in edges:
        m = (field >= lo) & (field <= hi)
        if not m.any():
            continue
        d = {"n": int(m.sum())}
        if (np.abs(y[m]) < MATE).any():
            d["mae"] = f2(np.abs(y[m] - x[m])[np.abs(y[m]) < MATE].mean())
            d["mean_signed"] = f2((y[m] - x[m])[np.abs(y[m]) < MATE].mean())
        mm = m & (np.abs(x) >= 30) & (np.abs(y) >= 30)
        d["sign_agree_both_ge30"] = f2((np.sign(x[mm]) == np.sign(y[mm])).mean()) if mm.any() else None
        out[f"{lo}-{hi}"] = d
    return out


def pava(y, w):
    """Pool-adjacent-violators: monotone non-decreasing least-squares fit with weights w."""
    blocks = []
    for i in range(len(y)):
        blocks.append([i, i + 1, float(w[i]), float(w[i]) * float(y[i])])
        while len(blocks) > 1 and blocks[-2][3] / blocks[-2][2] > blocks[-1][3] / blocks[-1][2]:
            b = blocks.pop()
            a = blocks.pop()
            blocks.append([a[0], b[1], a[2] + b[2], a[3] + b[3]])
    out = np.empty(len(y), np.float64)
    for s, e, sw, swy in blocks:
        out[s:e] = swy / sw
    return out


def calibration(x, y, n_bins=41, x_range=None):
    """Equal-width bins over the file's label range, then a weighted isotonic (PAVA) fit.

    x = mean label in the bin, p = mean Stockfish 19 win probability in the bin; the fit is forced monotone
    with PAVA so sparse bins cannot create a local spike. When `x_range` (the file's full label range) extends
    beyond the graded sample, the curve is extended by a linear fit of logit(p) over the nearest three bins,
    so labels outside the graded sample are not all clamped to the last sampled bin. 41 bins give ~240
    positions per bin on the 10,000 position samples. The output uses the same `x_cp_stm`/`p_stm` keys as
    nets/t80-calibration.json, so tools/rescale_scores.py could read it, but nothing here applies it.
    """
    lo, hi = x_range if x_range else (float(x.min()), float(x.max()))
    edges = np.linspace(lo, hi, n_bins + 1)
    b = np.clip(np.digitize(x, edges[1:-1]), 0, n_bins - 1)
    p = win_prob(y)
    xs, vals, counts = [], [], []
    for i in range(n_bins):
        m = b == i
        xs.append(x[m].mean() if m.any() else np.nan)
        vals.append(p[m].mean() if m.any() else np.nan)
        counts.append(int(m.sum()))
    xs, vals = np.array(xs), np.array(vals)
    ok = ~np.isnan(vals)
    fit = pava(np.clip(vals[ok], 0.001, 0.999), np.array(counts)[ok])
    err = np.abs(fit - vals[ok]).mean()
    xs, fit = xs[ok], fit

    def logit(v):
        return np.log(v / (1 - v))

    def sigmoid(v):
        return 1 / (1 + np.exp(-v))

    if xs[0] > lo:
        k = min(3, len(xs))
        a = np.polyfit(xs[:k], logit(fit[:k]), 1)
        xs = np.insert(xs, 0, lo)
        fit = np.insert(fit, 0, np.clip(sigmoid(a[0] * lo + a[1]), 0.001, 0.999))
    if xs[-1] < hi:
        k = min(3, len(xs))
        a = np.polyfit(xs[-k:], logit(fit[-k:]), 1)
        xs = np.append(xs, hi)
        fit = np.append(fit, np.clip(sigmoid(a[0] * hi + a[1]), 0.001, 0.999))
    fit = np.maximum.accumulate(np.clip(fit, 0.001, 0.999))
    return xs, fit, counts, err


def brier(x, y, key, xp, pp):
    outcome = key["result"].astype(np.int64) - 1  # White's view
    stm_outcome = outcome * np.where(key["stm"] == 0, 1, -1)
    score = (stm_outcome + 1) / 2.0  # 1 win, 0.5 draw, 0 loss for the side to move
    p_label = 1.0 / (1.0 + np.exp(-np.clip(x, -3000, 3000) / SCALE))
    p_sf = win_prob(y)
    p_cal = np.interp(x, xp, pp)
    return {"brier_label": f2(((p_label - score) ** 2).mean()),
            "brier_sf19": f2(((p_sf - score) ** 2).mean()),
            "brier_calibrated": f2(((p_cal - score) ** 2).mean())}


def after_calibration(x, y, key, folds=5, x_range=None):
    """How much of the label-vs-SF19 gap is scale? Fit the calibration on 4/5 of the sample, evaluate on the
    held-out fifth (5-fold cross-validation), then report the residual MAE, slope and large-difference rates."""
    nonmate = np.abs(y) < MATE
    pcs = np.array([int(v).bit_count() for v in key["occ"]])
    xp, pp, _, _ = calibration(x, y, x_range=x_range)
    p = np.interp(x, xp, pp)
    cp = 400 * np.log(p / (1 - p))
    ins = {"mae": f2(np.abs(y - cp)[nonmate].mean()), "median_abs": f2(np.median(np.abs(y - cp)[nonmate])),
           "large_diff_gt_100": f2((np.abs(y - cp)[nonmate] > 100).mean()),
           "large_diff_gt_300": f2((np.abs(y - cp)[nonmate] > 300).mean()),
           "large_diff_gt_600": f2((np.abs(y - cp)[nonmate] > 600).mean())}
    m = nonmate & (np.abs(cp) <= 2000)
    ins["slope"] = f2(np.polyfit(cp[m], y[m], 1)[0]) if m.sum() > 10 else None
    fold = np.arange(len(x)) % folds
    cv = {k: [] for k in ("mae", "slope", "gt100", "gt300", "gt600")}
    by_pieces = {f"{lo}-{hi}": [] for lo, hi in PIECES}
    for k in range(folds):
        tr, te = fold != k, fold == k
        xp, pp, _, _ = calibration(x[tr], y[tr], x_range=x_range)
        cp = 400 * np.log(np.interp(x[te], xp, pp) / (1 - np.interp(x[te], xp, pp)))
        mm = nonmate[te]
        cv["mae"].append(np.abs(y[te][mm] - cp[mm]).mean())
        cv["gt100"].append((np.abs(y[te][mm] - cp[mm]) > 100).mean())
        cv["gt300"].append((np.abs(y[te][mm] - cp[mm]) > 300).mean())
        cv["gt600"].append((np.abs(y[te][mm] - cp[mm]) > 600).mean())
        s = mm & (np.abs(cp) <= 2000)
        if s.sum() > 10:
            cv["slope"].append(np.polyfit(cp[s], y[te][s], 1)[0])
        for lo, hi in PIECES:
            b = mm & (pcs[te] >= lo) & (pcs[te] <= hi)
            if b.any():
                by_pieces[f"{lo}-{hi}"].append(np.abs(y[te][b] - cp[b]).mean())
    return {"in_sample": ins,
            "cv5": {"mae": f2(np.mean(cv["mae"])), "slope": f2(np.mean(cv["slope"])),
                    "large_diff_gt_100": f2(np.mean(cv["gt100"])), "large_diff_gt_300": f2(np.mean(cv["gt300"])),
                    "large_diff_gt_600": f2(np.mean(cv["gt600"]))},
            "cv5_mae_by_pieces": {k: f2(np.mean(v)) for k, v in by_pieces.items() if v}}


def analyse(meta_path, label, x_range=None):
    key, x, y = load(meta_path)
    pcs = np.array([int(v).bit_count() for v in key["occ"]])
    fm = key["fullmove"].astype(np.int64)
    xp, pp, counts, err = calibration(x, y, x_range=x_range)
    out = {"label": label, "meta": meta_path, "meta_sha256": sha256(meta_path),
           "metrics": base_metrics(x, y),
           "after_calibration": after_calibration(x, y, key, x_range=x_range),
           "by_pieces": by_group(key, x, y, PIECES, pcs),
           "by_fullmove": by_group(key, x, y, PLIES, fm),
           "by_label_range": by_group(key, x, y, RANGES, x),
           "brier": brier(x, y, key, xp, pp),
           "calibration": {"x_cp_stm": [f2(v) for v in xp], "p_stm": [f2(v) for v in pp],
                           "bins_with_data": int(sum(1 for c in counts if c)),
                           "mean_abs_bin_error": f2(err)}}
    return out, xp, pp


def main():
    calib_dir, out_path = sys.argv[1], sys.argv[2]
    t80_meta = sys.argv[3] if len(sys.argv) > 3 else None
    t80_cal = sys.argv[4] if len(sys.argv) > 4 else None
    work = sys.argv[5] if len(sys.argv) > 5 else None
    R = {"config": {"engine": "Stockfish 19", "nodes": 20000, "threads": 1, "hash_mb": 16,
                    "grader": "tools/grade.py", "scale": SCALE, "mate_raw": MATE},
         "files": {}}
    for name in FILES:
        meta = os.path.join(calib_dir, f"calib-{name}.sf19.meta.npz")
        if not os.path.exists(meta):
            print(f"missing {meta}", flush=True)
            continue
        x_range = None
        if work:
            rec = np.fromfile(os.path.join(work, f"mb-{name}.bin"), dtype=RECORD)
            lab = rec["score"].astype(np.int64) * np.where(rec["stm"] == 0, 1, -1)
            x_range = (float(lab.min()), float(lab.max()))
        res, xp, pp = analyse(meta, name, x_range=x_range)
        res["label_range"] = x_range
        res["calibration"].update({
            "source": f"official-stockfish/master-binpacks {name}, 10,000 positions graded by Stockfish 19 "
                      "at 20k nodes (1 thread, 16 MB hash)",
            "sample": os.path.join(calib_dir, f"calib-{name}.bin"),
            "sample_sha256": sha256(os.path.join(calib_dir, f"calib-{name}.bin")),
            "x_range": x_range})
        R["files"][name] = res
        with open(os.path.join(calib_dir, f"calibration-{name}.json"), "w") as f:
            json.dump(res["calibration"], f, indent=1)
    if t80_meta and os.path.exists(t80_meta):
        res, xp, pp = analyse(t80_meta, "T80 2024-01 (reference)")
        R["files"]["T80 reference"] = res
        if t80_cal and os.path.exists(t80_cal):
            old = json.load(open(t80_cal))
            old_p = np.interp(xp, old["x_cp_stm"], old["p_stm"])
            R["t80_builder_check"] = {"max_abs_diff": f2(np.abs(old_p - pp).max()),
                                      "mean_abs_diff": f2(np.abs(old_p - pp).mean())}
    with open(out_path, "w") as f:
        json.dump(R, f, indent=1)
    # readable summary
    keys = ["n", "n_mate", "pearson", "spearman", "mae", "median_abs", "mean_signed_y_minus_x",
            "ols_slope_y_on_x_abs_le_2000", "sign_agree_both_ge30", "sign_agree_both_ge100",
            "large_diff_gt_100", "large_diff_gt_300", "large_diff_gt_600",
            "label_near0_sf_decisive", "label_decisive_sf_near0", "mate_positions",
            "mate_label_sign_agrees", "mate_label_abs_ge_1000", "mate_label_abs_le_50"]
    names = list(R["files"])
    print("metric".ljust(32) + "".join(n[:22].rjust(24) for n in names))
    for k in keys:
        print(k.ljust(32) + "".join(str(R["files"][n]["metrics"].get(k)).rjust(24) for n in names))
    for n in names:
        b = R["files"][n]["brier"]
        print(f"{n}: Brier label {b['brier_label']}  SF19 {b['brier_sf19']}  calibrated {b['brier_calibrated']}")
    if "t80_builder_check" in R:
        print("T80 builder check:", R["t80_builder_check"])


if __name__ == "__main__":
    main()

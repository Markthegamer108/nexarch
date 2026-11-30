#!/usr/bin/env python3
"""master-binpacks audit: per-file statistics and label comparison.

usage: analyze_mb.py WORK_DIR TREE.json OUT.json [CALIBRATION.json]

Reads the samples written by sample_mb.sh and, when the overlap passes have finished, the fpstream.py
outputs and the T80 corpus samples. Scores are the converter's raw cp (score*100/208, White's view),
i.e. before any rescaling. Prints a readable summary and writes all numbers to OUT.json.
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "t91-audit"))
import numpy as np  # noqa: E402

from fpstream import RECORD, fingerprint  # noqa: E402

W, TREE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
CAL = sys.argv[4] if len(sys.argv) > 4 else None
VAL = np.array([1, 3, 3, 5, 9, 0])
FM_BUCKETS = [(1, 5), (6, 10), (11, 15), (16, 20), (21, 30), (31, 40), (41, 60), (61, 100), (101, 10**6)]
PC_BUCKETS = [(30, 32), (26, 29), (20, 25), (13, 19), (7, 12), (2, 6)]
EXACT = ["t80-jan", "t80-feb", "t80-mar", "selfplay", "graded-g3"]
PROXY = ["lichess-evals-partial", "fishnet-2024-07-proxy"]
rng = np.random.default_rng(20261129)
R = {}


def f2(x):
    return float(round(float(x), 4))


def board(rec):
    bits = ((rec["occ"][:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    nib = np.empty((len(rec), 32), np.int64)
    nib[:, 0::2] = rec["pcs"] & 0xF
    nib[:, 1::2] = rec["pcs"] >> 4
    k = np.clip(np.cumsum(bits, axis=1) - 1, 0, 31)
    return np.where(bits, np.take_along_axis(nib, k, axis=1), -1)


def score_stats(rec):
    """The converter stores score and result from White's view (result = white ? e.result : -e.result).

    This is checked, not assumed: with the raw result byte the result agrees with the sign of the score for
    98-99% of positions with |score| > 300, in every source; flipping it by side to move drops that to ~49%.
    """
    s = rec["score"].astype(np.int64)
    a = np.abs(s)
    res = rec["result"].astype(np.int64) - 1
    cap = int(a.max())
    out = {"n": int(len(s)), "mean": f2(s.mean()), "std": f2(s.std()),
           "pct": {str(p): f2(np.percentile(s, p)) for p in (1, 5, 25, 50, 75, 95, 99)},
           "abs_le_20": f2((a <= 20).mean()), "abs_le_50": f2((a <= 50).mean()), "abs_le_100": f2((a <= 100).mean()),
           "abs_gt_300": f2((a > 300).mean()), "abs_gt_500": f2((a > 500).mean()),
           "abs_gt_1000": f2((a > 1000).mean()), "max_abs": cap, "at_max_abs": f2((a == cap).mean()),
           "zero": f2((s == 0).mean()),
           "white_win": f2((res == 1).mean()), "draw": f2((res == 0).mean()), "black_win": f2((res == -1).mean()),
           "result_codes": {str(int(k)): int(v) for k, v in zip(*np.unique(res, return_counts=True))},
           "stm_white": f2((rec["stm"] == 0).mean())}
    big = a > 300
    if big.any():
        sign = np.sign(s[big])
        r = res[big]
        out["gt300_result_agrees"] = f2((r == sign).mean())
        out["gt300_result_draw"] = f2((r == 0).mean())
        out["gt300_result_opposite"] = f2((r == -sign).mean())
    draws = {}
    for lo, hi in ((0, 50), (51, 150), (151, 300), (301, 600), (601, 1500), (1501, 10**6)):
        m = (a >= lo) & (a <= hi)
        draws[f"{lo}-{hi}"] = {"share": f2(m.mean()), "draw_rate": f2((res[m] == 1).mean()) if m.any() else None}
    out["draw_rate_by_abs_score"] = draws
    y = res.astype(np.float64) / 2
    x = np.clip(s, -4000, 4000).astype(np.float64)
    best = None
    for k in np.geomspace(30, 3000, 300):
        p = np.clip(1 / (1 + np.exp(-x / k)), 1e-6, 1 - 1e-6)
        ll = -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()
        if best is None or ll < best[1]:
            best = (k, ll)
    out["logistic_k_cp"] = f2(best[0])
    return out


def phase_stats(rec):
    fm = rec["fullmove"].astype(np.int64)
    pc = np.array([int(x).bit_count() for x in rec["occ"]])
    out = {"fullmove_median": f2(np.median(fm)), "fullmove_1_share": f2((fm == 1).mean()),
           "pieces_mean": f2(pc.mean()),
           "fullmove_buckets": {f"{lo}-{hi}": f2(((fm >= lo) & (fm <= hi)).mean()) for lo, hi in FM_BUCKETS},
           "piece_buckets": {f"{lo}-{hi}": f2(((pc >= lo) & (pc <= hi)).mean()) for lo, hi in PC_BUCKETS}}
    b = board(rec)
    wq, bq = (b == 4).any(1), (b == 10).any(1)
    out["queens_both"], out["queens_none"] = f2((wq & bq).mean()), f2((~wq & ~bq).mean())
    mat = np.zeros(len(rec), np.int64)
    for t in range(5):
        mat += VAL[t] * ((b == t).sum(1) - (b == t + 6).sum(1))
    out["material_imbalance_ge2"] = f2((np.abs(mat) >= 2).mean())
    out["material_imbalance_ge3"] = f2((np.abs(mat) >= 3).mean())
    return out


def diversity(rec, n_eq):
    sub = rec[rng.choice(len(rec), n_eq, replace=False)] if len(rec) > n_eq else rec
    b = board(sub)
    sq = np.uint64(1) << np.arange(64, dtype=np.uint64)
    wp = np.bitwise_or.reduce(np.where(b == 0, sq, np.uint64(0)), axis=1)
    bp = np.bitwise_or.reduce(np.where(b == 6, sq, np.uint64(0)), axis=1)
    pawn = np.unique(np.stack([wp, bp], 1), axis=0)
    return {"n": int(len(sub)), "distinct_positions": f2(len(np.unique(fingerprint(sub))) / len(sub)),
            "distinct_pawn_structures": f2(len(pawn) / len(sub))}


def opening_diversity(recs, fullmove, k=None):
    sel = {n: r[r["fullmove"] == fullmove] for n, r in recs.items()}
    k = k or min(len(s) for s in sel.values())
    out = {"k": int(k)}
    for n, s in sel.items():
        s = s[rng.choice(len(s), k, replace=False)] if len(s) > k else s
        out[n] = f2(len(np.unique(fingerprint(s))) / max(1, len(s)))
    return out


def main():
    tree = {x["path"]: x["size"] for x in json.load(open(TREE)) if x["type"] == "file"}
    log = open(os.path.join(W, "sample_mb.log")).read()
    ver = {}
    for m in re.finditer(r"^(\S+) counts: binpack2nexarch: (\d+) positions read, \d+ sampled, (\d+) kept "
                         r"\(skipped: (\d+) marked, (\d+) in check, (\d+) capture/promotion\) \| chunk bytes (\d+)$",
                         log, re.M):
        n, read, kept, marked, check, noisy, nbytes = m.group(1), *(int(m.group(i)) for i in range(2, 8))
        size = tree[n + ".binpack"]
        bpp = nbytes / read
        ver[n] = {"file": n + ".binpack", "bytes": size, "sample_positions": read,
                  "bytes_per_position": f2(bpp), "estimated_positions": int(size / bpp),
                  "marked_rate": f2(marked / read), "in_check_rate": f2(check / read),
                  "capture_rate": f2(noisy / read), "filter_keep_rate": f2(kept / read),
                  "estimated_after_filter": int(size / bpp * kept / read)}
    R["files"] = ver
    R["totals"] = {"bytes": int(sum(v["bytes"] for v in ver.values())),
                   "estimated_positions": int(sum(v["estimated_positions"] for v in ver.values())),
                   "estimated_after_filter": int(sum(v["estimated_after_filter"] for v in ver.values()))}
    recs = {}
    for p in sorted(glob.glob(os.path.join(W, "mb-*.bin"))):
        n = os.path.basename(p)[3:-4]
        recs[n] = np.fromfile(p, dtype=RECORD)
    R["scores"] = {n: score_stats(r) for n, r in recs.items()}
    R["phase"] = {n: phase_stats(r) for n, r in recs.items()}
    n_eq = min(len(r) for r in recs.values())
    R["diversity_equal_n"] = {n: diversity(r, n_eq) for n, r in recs.items()}
    R["opening_diversity"] = {f"fullmove_{m}": opening_diversity(recs, m) for m in (5, 8, 12)}
    if CAL:
        cal = json.load(open(CAL))
        xp, fp = np.array(cal["x_cp_stm"]), np.array(cal["p_stm"])

        def rescale(rec):
            sign = np.where(rec["stm"] == 0, 1.0, -1.0)
            p = np.clip(np.interp(rec["score"].astype(np.float64) * sign, xp, fp), 0.001, 0.999)
            s = np.round(400 * np.log(p / (1 - p)) * sign)
            a = np.abs(s)
            return {"std": f2(s.std()), "abs_le_50": f2((a <= 50).mean()), "abs_gt_500": f2((a > 500).mean()),
                    "pct": {str(q): f2(np.percentile(s, q)) for q in (5, 25, 50, 75, 95)}}
        R["t80_calibration_applied"] = {n: rescale(r) for n, r in recs.items()}
    # UHO 8-move match book: does the sample contain the book positions?
    uho = np.load(os.path.join(W, "uho-8mvs-fps.npy"))
    R["uho_book"] = {"positions": int(len(uho))}
    for n, r in recs.items():
        f = fingerprint(r)
        idx = np.searchsorted(uho, f)
        idx[idx == len(uho)] = 0
        hit = uho[idx] == f
        u = np.unique(f)
        ui = np.searchsorted(uho, u)
        ui[ui == len(uho)] = 0
        R["uho_book"][n] = {"sample_positions_matching_book": f2(hit.mean()),
                            "book_positions_present": f2((uho[ui] == u).mean()),
                            "distinct_book_positions_matched": int((uho[ui] == u).sum())}
    # same-position labels against the T80 corpus samples, if the overlap passes have run
    t80 = {m: os.path.join(W, f"t80-{m}-corpus-sample.bin") for m in ("jan", "feb", "mar")}
    if all(os.path.exists(p) for p in t80.values()):
        corpus = np.concatenate([np.fromfile(p, dtype=RECORD) for p in t80.values()])
        cf = fingerprint(corpus)
        order = np.argsort(cf)
        cf, cs = cf[order], corpus["score"][order].astype(np.float64)
        cmp = {}
        for n, r in recs.items():
            f = fingerprint(r)
            pos = np.searchsorted(cf, f)
            pos[pos == len(cf)] = 0
            hit = cf[pos] == f
            if hit.sum() < 50:
                cmp[n] = {"positions": int(hit.sum())}
                continue
            x, y = cs[pos[hit]], r["score"][hit].astype(np.float64)
            mid = (np.abs(x) <= 600) & (np.abs(y) <= 600)
            cmp[n] = {"positions": int(hit.sum()), "share_of_sample": f2(hit.mean()),
                      "pearson": f2(np.corrcoef(x, y)[0, 1]), "median_abs_diff": f2(np.median(np.abs(y - x))),
                      "mean_t80_minus_mb": f2((x - y).mean()),
                      "ols_slope_mb_on_t80_within_600": f2(np.polyfit(x[mid], y[mid], 1)[0]) if mid.sum() > 10 else None,
                      "mean_fullmove": f2(r["fullmove"][hit].mean())}
        R["same_position_t80"] = cmp
    # overlap fractions, if the passes have run
    fp_path = os.path.join(W, "mb-fps.npy")
    if os.path.exists(fp_path):
        ufp = np.load(fp_path)
        ov = {}
        for name in EXACT + PROXY:
            p = os.path.join(W, f"ov-{name}.npz")
            if os.path.exists(p):
                z = np.load(p)
                assert np.array_equal(z["fps"], ufp)
                ov[name] = z
        inc = np.zeros(len(ufp), bool)
        for name in EXACT:
            if name in ov:
                inc |= ov[name]["count"] > 0
        inp = np.zeros(len(ufp), bool)
        for name in PROXY:
            if name in ov:
                inp |= ov[name]["count"] > 0
        R["overlap"] = {}
        for n, r in recs.items():
            idx = np.searchsorted(ufp, fingerprint(r))
            o = {"records": int(len(r)), "distinct_in_sample": int(len(np.unique(idx)))}
            for name in ov:
                o[name] = f2((ov[name]["count"][idx] > 0).mean())
            o["exact_corpus_any"] = f2(inc[idx].mean())
            o["exact_or_proxy_any"] = f2((inc | inp)[idx].mean())
            o["by_fullmove_exact"] = {f"{lo}-{hi}": [f2(((r["fullmove"] >= lo) & (r["fullmove"] <= hi)).mean()),
                                                     f2(inc[idx][(r["fullmove"] >= lo) & (r["fullmove"] <= hi)].mean())]
                                      for lo, hi in FM_BUCKETS}
            R["overlap"][n] = o
    with open(OUT, "w") as f:
        json.dump(R, f, indent=1)
    print(json.dumps(R, indent=1))


if __name__ == "__main__":
    main()

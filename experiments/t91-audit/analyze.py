#!/usr/bin/env python3
"""T91 pre-acquisition audit: statistics, overlap and label comparison.

usage: analyze.py WORK_DIR CALIBRATION.json OUT.json

Reads the samples written by sample_t91.sh / overlap_passes.sh and the fpstream.py outputs, prints a
readable summary and writes all numbers to OUT.json. Scores are the converter's raw cp (score*100/208,
White's view), i.e. before tools/rescale_scores.py, for T91 and T80 alike.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from fpstream import RECORD, fingerprint  # noqa: E402

W, CAL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
T91 = {"jan": "t91-01-jan-range.bin", "feb": "t91-02-feb-range.bin", "mar-range": "t91-03-mar-range.bin",
       "mar-spread": "t91-03-mar-spread.bin", "apr": "t91-04-apr-range.bin", "may": "t91-05-may-range.bin"}
T80 = {"jan": "t80-jan-corpus-sample.bin", "feb": "t80-feb-corpus-sample.bin", "mar": "t80-mar-corpus-sample.bin"}
EXACT = ["t80-jan", "t80-feb", "t80-mar", "selfplay", "graded-g3"]
PROXY = ["lichess-evals-partial", "fishnet-2024-07-proxy"]
CARD = {  # dataset card table, revision 71c0e79b
    "01-jan": (1_962_156_826, 609_896_392), "02-feb": (948_142_971, 294_035_947),
    "03-mar": (496_443_532, 143_815_035), "04-apr": (422_847_598, 122_263_996),
    "05-may": (609_640_539, 189_633_553)}
MAR_KEPT = 349_534_911  # exact full-file count from binpack2nexarch (our filter)
VAL = np.array([1, 3, 3, 5, 9, 0])
FM_BUCKETS = [(1, 5), (6, 10), (11, 15), (16, 20), (21, 30), (31, 40), (41, 60), (61, 100), (101, 10**6)]
PC_BUCKETS = [(30, 32), (26, 29), (20, 25), (13, 19), (7, 12), (2, 6)]
rng = np.random.default_rng(20261129)
R = {}


def f2(x):
    return float(round(float(x), 4))


def load(name):
    return np.fromfile(os.path.join(W, name), dtype=RECORD)


def board(rec):
    """(N, 64) piece codes, -1 for empty, else colour*6 + type (pawn 0 .. king 5), as packed by the converter."""
    bits = ((rec["occ"][:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    nib = np.empty((len(rec), 32), np.int64)
    nib[:, 0::2] = rec["pcs"] & 0xF
    nib[:, 1::2] = rec["pcs"] >> 4
    k = np.clip(np.cumsum(bits, axis=1) - 1, 0, 31)
    return np.where(bits, np.take_along_axis(nib, k, axis=1), -1)


def score_stats(rec):
    s = rec["score"].astype(np.int64)
    a = np.abs(s)
    cap = int(a.max())
    res = rec["result"]
    out = {"n": int(len(s)), "mean": f2(s.mean()), "std": f2(s.std()),
           "pct": {str(p): f2(np.percentile(s, p)) for p in (1, 5, 25, 50, 75, 95, 99)},
           "abs_le_20": f2((a <= 20).mean()), "abs_le_50": f2((a <= 50).mean()), "abs_le_100": f2((a <= 100).mean()),
           "abs_gt_300": f2((a > 300).mean()), "abs_gt_500": f2((a > 500).mean()),
           "abs_gt_1000": f2((a > 1000).mean()), "max_abs": cap, "at_max_abs": f2((a == cap).mean()),
           "zero": f2((s == 0).mean()),
           "zero_spike": f2((s == 0).sum() / max(1.0, ((s == 1).sum() + (s == -1).sum()) / 2)),
           "white_win": f2((res == 2).mean()), "draw": f2((res == 1).mean()), "black_win": f2((res == 0).mean()),
           "stm_white": f2((rec["stm"] == 0).mean())}
    # exact zeros split by tablebase range: <=6 pieces (T91 '69gb6p') / <=7 (T80 '2tb7p') can be TB draws
    pc = np.array([int(v).bit_count() for v in rec["occ"]])
    z = s == 0
    out["zero_share_le6_pieces"] = f2((pc[z] <= 6).mean()) if z.any() else None
    out["zero_share_7_pieces"] = f2((pc[z] == 7).mean()) if z.any() else None
    for name, m in (("gt7", pc > 7), ("le6", pc <= 6)):
        sm = s[m]
        out[f"zero_{name}"] = f2((sm == 0).mean())
        out[f"zero_spike_{name}"] = f2((sm == 0).sum() / max(1.0, ((sm == 1).sum() + (sm == -1).sum()) / 2))
    out["zero_decisive_gt7"] = f2((z & (pc > 7) & (res != 1)).mean())
    # result vs label sign for clearly decided labels
    big = a > 300
    sign = np.sign(s[big])
    r = res[big].astype(np.int64) - 1
    out["gt300_result_agrees"] = f2((r == sign).mean())
    out["gt300_result_draw"] = f2((r == 0).mean())
    out["gt300_result_opposite"] = f2((r == -sign).mean())
    draws = {}
    for lo, hi in ((0, 50), (51, 150), (151, 300), (301, 600), (601, 1500), (1501, 10**6)):
        m = (a >= lo) & (a <= hi)
        draws[f"{lo}-{hi}"] = {"share": f2(m.mean()), "draw_rate": f2((res[m] == 1).mean()) if m.any() else None}
    out["draw_rate_by_abs_score"] = draws
    # expected score vs label: fit E[result/2] = sigmoid(score / k)
    y = res.astype(np.float64) / 2
    x = np.clip(s, -4000, 4000).astype(np.float64)
    best = None
    for k in np.geomspace(30, 3000, 400):
        p = np.clip(1 / (1 + np.exp(-x / k)), 1e-6, 1 - 1e-6)
        ll = -(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()
        if best is None or ll < best[1]:
            best = (k, ll)
    out["logistic_k_cp"] = f2(best[0])
    return out


def phase_stats(rec):
    fm = rec["fullmove"].astype(np.int64)
    pc = np.array([int(x).bit_count() for x in rec["occ"]])
    out = {"fullmove_median": f2(np.median(fm)), "pieces_mean": f2(pc.mean()),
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
    t91 = {k: load(v) for k, v in T91.items()}
    t80 = {k: load(v) for k, v in T80.items()}
    # ---- upstream verification from ranges -------------------------------------------------------------
    tree = {x["path"]: x["size"] for x in json.load(open(os.path.join(W, "tree.json"))) if x["type"] == "file"}
    ver = {}
    for line in open(os.path.join(W, "sample_t91.log")):
        m = re.match(r"(\d\d-\w+) counts: binpack2nexarch: (\d+) positions read, \d+ sampled, (\d+) kept "
                     r"\(skipped: (\d+) marked, (\d+) in check, (\d+) capture/promotion\) \| chunk bytes (\d+)", line)
        if not m:
            continue
        mon = m.group(1)
        read, kept, marked, check, noisy, nbytes = (int(m.group(i)) for i in range(2, 8))
        size = tree[f"test91-2026-{mon}-69gb6p.min-v2.v6.binpack"]
        bpp = nbytes / read
        card_pos, card_marked = CARD[mon]
        ver[mon] = {"range_positions": read, "range_bytes_per_position": f2(bpp),
                    "card_bytes_per_position": f2(size / card_pos),
                    "estimated_positions": int(size / bpp), "card_positions": card_pos,
                    "estimate_vs_card": f2(size / bpp / card_pos - 1),
                    "range_marked_rate": f2(marked / read), "card_marked_rate": f2(card_marked / card_pos),
                    "range_in_check": check, "range_extra_capture_rate": f2(noisy / read),
                    "card_trainable": card_pos - card_marked,
                    "our_trainable_estimate": int(card_pos - card_marked - card_pos * noisy / read)}
    R["verification"] = ver
    R["our_trainable_total_estimate"] = int(sum(v["our_trainable_estimate"] for v in ver.values()))
    # ---- labels and phase ---------------------------------------------------------------------------------
    R["scores"] = {**{f"t91-{k}": score_stats(v) for k, v in t91.items()},
                   **{f"t80-{k}-corpus": score_stats(v) for k, v in t80.items()}}
    R["phase"] = {**{f"t91-{k}": phase_stats(v) for k, v in t91.items()},
                  **{f"t80-{k}-corpus": phase_stats(v) for k, v in t80.items()}}
    # T80 calibration applied to both (what reusing nets/t80-calibration.json would do)
    cal = json.load(open(CAL))
    xp, fp = np.array(cal["x_cp_stm"]), np.array(cal["p_stm"])

    def rescale(rec):
        sign = np.where(rec["stm"] == 0, 1.0, -1.0)
        p = np.clip(np.interp(rec["score"].astype(np.float64) * sign, xp, fp), 0.001, 0.999)
        s = np.round(400 * np.log(p / (1 - p)) * sign)
        a = np.abs(s)
        return {"std": f2(s.std()), "abs_le_50": f2((a <= 50).mean()), "abs_gt_500": f2((a > 500).mean()),
                "pct": {str(q): f2(np.percentile(s, q)) for q in (5, 25, 50, 75, 95)}}
    R["t80_calibration_applied"] = {"t91-mar-spread": rescale(t91["mar-spread"]),
                                    **{f"t80-{k}-corpus": rescale(v) for k, v in t80.items()}}
    # ---- diversity at equal size --------------------------------------------------------------------------
    spread = {"t91-mar-spread": t91["mar-spread"], **{f"t80-{k}-corpus": v for k, v in t80.items()}}
    n_eq = min(len(v) for v in spread.values())
    R["diversity_equal_n"] = {k: diversity(v, n_eq) for k, v in spread.items()}
    allrec = {**{f"t91-{k}": v for k, v in t91.items() if k != "mar-range"},
              **{f"t80-{k}-corpus": v for k, v in t80.items()}}
    R["opening_diversity"] = {f"fullmove_{m}": opening_diversity(allrec, m) for m in (5, 8, 12)}
    # ---- overlap ------------------------------------------------------------------------------------------
    ufp = np.load(os.path.join(W, "t91-fps.npy"))
    ov = {}
    for name in EXACT + PROXY:
        z = np.load(os.path.join(W, f"ov-{name}.npz"))
        assert np.array_equal(z["fps"], ufp)
        ov[name] = z
        R.setdefault("sources", {})[name] = json.load(open(os.path.join(W, f"ov-{name}.json")))
    mult = np.load(os.path.join(W, "mult-t91-mar-full.npz"))
    assert np.array_equal(mult["fps"], ufp)
    in_exact = np.zeros(len(ufp), bool)
    for name in EXACT:
        in_exact |= ov[name]["count"] > 0
    in_proxy = np.zeros(len(ufp), bool)
    for name in PROXY:
        in_proxy |= ov[name]["count"] > 0
    in_t80 = np.zeros(len(ufp), bool)
    for name in ("t80-jan", "t80-feb", "t80-mar"):
        in_t80 |= ov[name]["count"] > 0
    R["overlap"] = {}
    for k, rec in t91.items():
        idx = np.searchsorted(ufp, fingerprint(rec))
        assert np.array_equal(ufp[idx], fingerprint(rec))
        fm = rec["fullmove"].astype(np.int64)
        o = {"records": int(len(rec)), "distinct_in_sample": int(len(np.unique(idx)))}
        for name in EXACT + PROXY:
            o[name] = f2((ov[name]["count"][idx] > 0).mean())
        o["t80_any"] = f2(in_t80[idx].mean())
        o["exact_corpus_any"] = f2(in_exact[idx].mean())
        o["exact_or_proxy_any"] = f2((in_exact | in_proxy)[idx].mean())
        o["by_fullmove_exact"] = {f"{lo}-{hi}": [f2(((fm >= lo) & (fm <= hi)).mean()),
                                                f2(in_exact[idx][(fm >= lo) & (fm <= hi)].mean())
                                                if ((fm >= lo) & (fm <= hi)).any() else None]
                                  for lo, hi in FM_BUCKETS}
        o["present_in_t91_mar_full"] = f2((mult["count"][idx] > 0).mean())
        R["overlap"][k] = o
    # ---- distinct and new positions in March (Horvitz-Thompson over the spread sample) ---------------------
    rec = t91["mar-spread"]
    idx = np.searchsorted(ufp, fingerprint(rec))
    c = mult["count"][idx].astype(np.float64)
    assert (c >= 1).all(), "every sampled March position must occur in the full March stream"
    w = MAR_KEPT / len(rec)
    fm = rec["fullmove"].astype(np.int64)
    R["mar_distinct"] = {
        "kept": MAR_KEPT, "sample": int(len(rec)), "singleton_share": f2((c == 1).mean()),
        "distinct_estimate": int(w * (1 / c).sum()),
        "distinct_not_in_exact_corpus": int(w * (1 / c[~in_exact[idx]]).sum()),
        "distinct_not_in_exact_or_proxy": int(w * (1 / c[~(in_exact | in_proxy)[idx]]).sum()),
        "records_not_in_exact_corpus": int(w * (~in_exact[idx]).sum()),
        "mean_multiplicity": f2(c.mean()), "max_multiplicity": int(c.max()),
        "multiplicity_by_fullmove": {f"{lo}-{hi}": f2(c[(fm >= lo) & (fm <= hi)].mean())
                                     if ((fm >= lo) & (fm <= hi)).any() else None for lo, hi in FM_BUCKETS}}
    # ---- same-position labels: T91 (full March stream) vs T80 corpus --------------------------------------
    c80 = sum(ov[n]["count"] for n in ("t80-jan", "t80-feb", "t80-mar")).astype(np.float64)
    s80 = sum(ov[n]["sum"] for n in ("t80-jan", "t80-feb", "t80-mar"))
    q80 = sum(ov[n]["sumsq"] for n in ("t80-jan", "t80-feb", "t80-mar"))
    c91, s91, q91 = mult["count"].astype(np.float64), mult["sum"], mult["sumsq"]
    both = (c80 > 0) & (c91 > 0)
    x, y = s80[both] / c80[both], s91[both] / c91[both]
    # fullmove of each fingerprint, from the samples
    fps_all = np.concatenate([fingerprint(v) for v in t91.values()])
    fm_all = np.concatenate([v["fullmove"] for v in t91.values()]).astype(np.int64)
    first = np.unique(fps_all, return_index=True)[1]
    fm_of = np.zeros(len(ufp), np.int64)
    fm_of[np.searchsorted(ufp, fps_all[first])] = fm_all[first]
    fmb = fm_of[both]
    rank = lambda v: np.argsort(np.argsort(v)).astype(np.float64)  # noqa: E731
    clear = (np.abs(x) >= 30) & (np.abs(y) >= 30)
    sd80 = np.sqrt(np.maximum(q80[both] / c80[both] - x ** 2, 0))[c80[both] >= 2]
    sd91 = np.sqrt(np.maximum(q91[both] / c91[both] - y ** 2, 0))[c91[both] >= 2]
    mid = (np.abs(x) <= 600) & (np.abs(y) <= 600)
    bins = {}
    for lo, hi in ((-10**6, -300), (-300, -100), (-100, -30), (-30, 30), (30, 100), (100, 300), (300, 10**6)):
        m = (x >= lo) & (x < hi)
        if m.any():
            bins[f"{lo}..{hi}"] = {"n": int(m.sum()), "t80_mean": f2(x[m].mean()), "t91_mean": f2(y[m].mean()),
                                   "t91_median": f2(np.median(y[m]))}
    R["same_position"] = {
        "positions": int(both.sum()), "pearson": f2(np.corrcoef(x, y)[0, 1]),
        "spearman": f2(np.corrcoef(rank(x), rank(y))[0, 1]),
        "mean_t91_minus_t80": f2((y - x).mean()), "median_abs_diff": f2(np.median(np.abs(y - x))),
        "mean_abs_diff": f2(np.abs(y - x).mean()),
        "sign_agreement_both_ge30": f2((np.sign(x[clear]) == np.sign(y[clear])).mean()) if clear.any() else None,
        "n_both_ge30": int(clear.sum()),
        "ols_slope_t91_on_t80_within_600": f2(np.polyfit(x[mid], y[mid], 1)[0]),
        "within_t80_sd_median": f2(np.median(sd80)) if len(sd80) else None,
        "within_t91_sd_median": f2(np.median(sd91)) if len(sd91) else None,
        "fullmove_median": f2(np.median(fmb)), "fullmove_le10_share": f2((fmb <= 10).mean()),
        "bins_by_t80_mean": bins}
    with open(OUT, "w") as f:
        json.dump(R, f, indent=1)
    print(json.dumps(R, indent=1))


if __name__ == "__main__":
    main()

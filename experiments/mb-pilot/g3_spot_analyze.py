#!/usr/bin/env python3
"""G3 step 3: compare the spot-check positions' calibrated labels (and their raw labels) with SF19.

usage: g3_spot_analyze.py G3_DIR REPO_DIR

Inputs (G3_DIR/spot): spot-index.npz and spot-selection.json (g3_spot_select.py); spot.sf19, spot.sf19.meta.npz
and spot-rerun.sf19.meta.npz (tools/grade.py with the calibration's command and referee-sf19.json).
Conventions are those of experiments/mb-calibration/analyze_calibration.py:
- every score is from the side to move; residual = SF19 - label, in cp;
- SF19 mate scores (+/-30000) are excluded from MAE, median, bias, correlation, slope and the large-residual
  shares, and are reported separately; sign agreement includes them;
- win probability p = 1 / (1 + exp(-cp / 400)), mates 0.999 / 0.001 (the calibration's own scale).
Two estimates are reported for every group:
- "sample": the 1,000 positions as drawn (equal allocation over strata, so decisive positions are
  over-represented);
- "population": each position weighted by stratum population / stratum sample size, i.e. the estimate for
  the 100M pilot positions as they would be trained on. The G3 gate (residual MAE <= 60 cp) is evaluated on
  this estimate; both are reported.
95% intervals: stratified bootstrap (resampling within each source x stratum cell), 2,000 replicates.
FENs are produced by tools/relabel_ensemble.to_fen, the function tools/grade.py used to feed SF19.
Writes spot/spot-check.csv (one row per position), spot/spot-check.npz (the same columns) and
spot/g3-spot-check.json (all metrics).
"""
import csv
import json
import math
import os
import sys

import chess
import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
PHASES = ["middlegame_ge21", "late_middlegame_11_20", "endgame_le10"]
BANDS = ["near_level_le50", "51_300", "gt300"]
PIECES = [(30, 32), (26, 29), (20, 25), (13, 19), (7, 12), (2, 6)]  # analyze_calibration.py buckets
GATE = 60.0
B = 2000
SEED = 20261130


def f4(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4)


def wquant(v, w, q):
    o = np.argsort(v, kind="stable")
    c = np.cumsum(w[o]) / w.sum()
    return float(v[o][min(len(v) - 1, int(np.searchsorted(c, q)))])


def wcorr(a, b, w):
    w = w / w.sum()
    ma, mb = (w * a).sum(), (w * b).sum()
    den = math.sqrt((w * (a - ma) ** 2).sum() * (w * (b - mb) ** 2).sum())
    return float((w * (a - ma) * (b - mb)).sum() / den) if den > 0 else None


def wslope(x, y, w):
    w = w / w.sum()
    mx, my = (w * x).sum(), (w * y).sum()
    den = (w * (x - mx) ** 2).sum()
    return float((w * (x - mx) * (y - my)).sum() / den) if den > 0 else None


def spearman(a, b):
    ra = np.argsort(np.argsort(a, kind="stable"), kind="stable").astype(np.float64)
    rb = np.argsort(np.argsort(b, kind="stable"), kind="stable").astype(np.float64)
    return float(np.corrcoef(ra, rb)[0, 1])


def make_metrics(mate_raw, scale):
    def p_of(v):
        p = 1 / (1 + np.exp(-np.clip(v, -20000, 20000) / scale))
        return np.where(v >= mate_raw, 0.999, np.where(v <= -mate_raw, 0.001, p))

    def metrics(x, y, w, rank=False):
        nm = np.abs(y) < mate_raw
        xn, yn, wn = x[nm].astype(np.float64), y[nm].astype(np.float64), w[nm]
        r = yn - xn
        a = np.abs(r)
        out = {"n": int(len(x)), "n_sf19_mate": int((~nm).sum())}
        if len(xn) < 3:
            return out
        out["mae"] = f4((wn * a).sum() / wn.sum())
        out["median_abs"] = f4(wquant(a, wn, 0.5))
        out["bias_sf19_minus_label"] = f4((wn * r).sum() / wn.sum())
        out["pearson"] = f4(wcorr(xn, yn, wn))
        if rank:
            out["spearman"] = f4(spearman(xn, yn))
        m = np.abs(xn) <= 2000
        out["ols_slope_sf19_on_label"] = f4(wslope(xn[m], yn[m], wn[m])) if m.sum() > 2 else None
        for t in (100, 300, 600):
            out[f"share_abs_residual_gt{t}"] = f4((wn * (a > t)).sum() / wn.sum())
        s = (np.abs(x) >= 30) & (np.abs(y) >= 30)
        out["sign_agree_both_ge30"] = f4((w[s] * (np.sign(x[s]) == np.sign(y[s]))).sum() / w[s].sum()) if s.any() else None
        out["mean_abs_dp"] = f4((w * np.abs(p_of(y) - p_of(x))).sum() / w.sum())
        return out

    return metrics, p_of


def main():
    g3, repo = sys.argv[1], sys.argv[2]
    sys.path.insert(0, os.path.join(repo, "tools"))
    from relabel_ensemble import MATE_RAW, SCALE, to_fen  # the grader's own FEN reconstruction

    metrics, p_of = make_metrics(MATE_RAW, SCALE)
    sp = os.path.join(g3, "spot")
    sel = json.load(open(os.path.join(sp, "spot-selection.json")))
    names = list(sel["sources"])
    z = np.load(os.path.join(sp, "spot-index.npz"))
    cal, raw = z["calibrated"], z["raw"]
    src, phase, band = z["source"].astype(np.int64), z["phase"].astype(np.int64), z["band"].astype(np.int64)
    n = len(cal)

    meta = np.load(os.path.join(sp, "spot.sf19.meta.npz"))
    graded = np.fromfile(os.path.join(sp, "spot.sf19"), RECORD)
    lut = {meta["key"][i].tobytes(): i for i in range(len(meta["key"]))}
    assert len(lut) == len(meta["key"]) == len(graded) == n, "grader output does not cover the sample exactly once"
    j = np.array([lut[cal[i].tobytes()] for i in range(n)])
    y = meta["raw"][:, 0].astype(np.int64)[j]
    graded_white = graded["score"].astype(np.int64)[j]
    rer = np.load(os.path.join(sp, "spot-rerun.sf19.meta.npz"))
    rlut = {rer["key"][i].tobytes(): int(rer["raw"][i, 0]) for i in range(len(rer["key"]))}
    rerun_identical = int(sum(rlut.get(cal[i].tobytes()) == int(y[i]) for i in range(n)))

    sgn = np.where(cal["stm"] == 0, 1, -1)
    xc = cal["score"].astype(np.int64) * sgn
    xr = raw["score"].astype(np.int64) * sgn
    mate = np.abs(y) >= MATE_RAW
    pcs = np.bitwise_count(np.ascontiguousarray(cal["occ"])).astype(np.int64)
    cell = src * 9 + phase * 3 + band
    pop = np.array(sum((sel["sources"][nm]["population_by_stratum"] for nm in names), []), np.float64)
    cnt = np.bincount(cell, minlength=18).astype(np.float64)
    w = pop[cell] / cnt[cell]  # pilot records represented by each spot position
    ones = np.ones(n)

    fens = [to_fen(cal[i]) for i in range(n)]
    status = []
    for f in fens:
        st = chess.Board(f).status()
        status.append([fl.name for fl in chess.Status if fl and fl in st])
    invalid = [i for i, s in enumerate(status) if s]

    def both(mask, rank=True):
        return {"sample": metrics(xc[mask], y[mask], ones[mask], rank=rank),
                "population": metrics(xc[mask], y[mask], w[mask])}

    R = {"inputs": {"spot_selection_sha256": sel["spot_index_sha256"], "spot_bin_sha256": sel["spot_bin_sha256"]},
         "conventions": {"residual": "SF19 - label, side to move, cp", "mate_raw": MATE_RAW, "scale": SCALE,
                         "mates": "excluded from MAE/median/bias/correlation/slope/large shares; included in sign "
                                  "agreement and mean |dp|",
                         "population_weight": "stratum population / stratum sample size",
                         "bootstrap": f"stratified within source x stratum, {B} replicates, seed {SEED}"},
         "grading": {"positions_graded": int(len(meta["key"])), "sf19_missing": int((meta["raw"][:, 0] == -32768).sum()),
                     "rerun_identical_scores": rerun_identical, "roles": [str(v) for v in meta["roles"]],
                     "engines": [str(v) for v in meta["engines"]]},
         "fen_validity": {"positions": n, "invalid": len(invalid),
                          "invalid_examples": [{"spot_id": i, "fen": fens[i], "status": status[i]} for i in invalid[:20]]}}

    allm = np.ones(n, bool)
    R["overall"] = both(allm)
    R["overall_raw_label"] = {"sample": metrics(xr, y, ones, rank=True), "population": metrics(xr, y, w)}
    R["by_source"] = {}
    for s, nm in enumerate(names):
        m = src == s
        R["by_source"][nm] = both(m)
        R["by_source"][nm]["raw_label"] = {"sample": metrics(xr[m], y[m], ones[m], rank=True),
                                           "population": metrics(xr[m], y[m], w[m])}
    R["by_phase"] = {PHASES[p]: both(phase == p) for p in range(3)}
    R["by_band"] = {BANDS[b]: both(band == b) for b in range(3)}
    R["by_source_phase"] = {f"{nm}/{PHASES[p]}": both((src == s) & (phase == p))
                            for s, nm in enumerate(names) for p in range(3)}
    R["by_source_band"] = {f"{nm}/{BANDS[b]}": both((src == s) & (band == b))
                           for s, nm in enumerate(names) for b in range(3)}
    R["by_cell"] = {f"{nm}/{PHASES[p]}/{BANDS[b]}": metrics(xc[m], y[m], ones[m])
                    for s, nm in enumerate(names) for p in range(3) for b in range(3)
                    if (m := (src == s) & (phase == p) & (band == b)).any()}
    R["by_source_pieces_population"] = {f"{nm}/{lo}-{hi}": metrics(xc[m], y[m], w[m])
                                        for s, nm in enumerate(names) for lo, hi in PIECES
                                        if (m := (src == s) & (pcs >= lo) & (pcs <= hi)).sum() >= 3}

    # stratified bootstrap of MAE and bias (population and sample estimates)
    rng = np.random.default_rng(SEED)
    cells = [np.flatnonzero(cell == c) for c in range(18)]
    nm_mask = ~mate
    groups = {"overall": allm, **{nm: src == s for s, nm in enumerate(names)}}
    acc = {g: {"mae_population": [], "mae_sample": [], "bias_population": []} for g in groups}
    for _ in range(B):
        ii = np.concatenate([rng.choice(c, len(c), replace=True) for c in cells if len(c)])
        for g, gm in groups.items():
            k = ii[gm[ii] & nm_mask[ii]]
            a = np.abs(y[k] - xc[k])
            acc[g]["mae_population"].append((w[k] * a).sum() / w[k].sum())
            acc[g]["mae_sample"].append(a.mean())
            acc[g]["bias_population"].append((w[k] * (y[k] - xc[k])).sum() / w[k].sum())
    R["bootstrap_95"] = {g: {k: [f4(np.percentile(v, 2.5)), f4(np.percentile(v, 97.5))] for k, v in d.items()}
                         for g, d in acc.items()}
    pm = R["overall"]["population"]["mae"]
    R["gate"] = {"criterion": f"population-weighted residual MAE <= {GATE} cp",
                 "population_mae": pm, "population_mae_95": R["bootstrap_95"]["overall"]["mae_population"],
                 "sample_mae": R["overall"]["sample"]["mae"],
                 "sample_mae_95": R["bootstrap_95"]["overall"]["mae_sample"],
                 "pass_population": bool(pm <= GATE), "pass_sample": bool(R["overall"]["sample"]["mae"] <= GATE),
                 "per_source_population_pass": {nm: bool(R["by_source"][nm]["population"]["mae"] <= GATE) for nm in names}}

    res = np.where(mate, np.nan, (y - xc).astype(np.float64))
    order = np.argsort(-np.nan_to_num(np.abs(res), nan=-1))
    R["largest_residuals"] = [{"spot_id": int(i), "source": names[src[i]], "stratum": f"{PHASES[phase[i]]}/{BANDS[band[i]]}",
                               "fen": fens[i], "raw_stm": int(xr[i]), "calibrated_stm": int(xc[i]), "sf19_stm": int(y[i]),
                               "residual": int(y[i] - xc[i])} for i in order[:15]]
    R["sf19_mates"] = [{"spot_id": int(i), "source": names[src[i]], "stratum": f"{PHASES[phase[i]]}/{BANDS[band[i]]}",
                        "fen": fens[i], "raw_stm": int(xr[i]), "calibrated_stm": int(xc[i]), "sf19_stm": int(y[i]),
                        "label_sign_agrees": bool(np.sign(xc[i]) == np.sign(y[i]))} for i in np.flatnonzero(mate)]

    res_str = {-1: "0-1", 0: "1/2-1/2", 1: "1-0"}
    cols = ["spot_id", "source", "phase", "band", "pieces", "side_to_move", "fullmove", "halfmove", "result_white",
            "pilot_file", "pilot_index", "raw_file_index", "fen", "fen_valid", "raw_label_white", "raw_label_stm",
            "calibrated_label_white", "calibrated_label_stm", "sf19_stm", "sf19_mate", "sf19_white",
            "sf19_record_label_white", "residual_sf19_minus_calibrated", "residual_sf19_minus_raw", "population_weight"]
    rows = []
    for i in range(n):
        nm = names[src[i]]
        rows.append([i, nm, PHASES[phase[i]], BANDS[band[i]], int(pcs[i]), "b" if cal["stm"][i] else "w",
                     int(cal["fullmove"][i]), int(cal["halfmove"][i]), res_str[int(cal["result"][i]) - 1],
                     os.path.basename(sel["sources"][nm]["calibrated_file"]), int(z["out_index"][i]), int(z["raw_index"][i]),
                     fens[i], int(not status[i]), int(raw["score"][i]), int(xr[i]), int(cal["score"][i]), int(xc[i]),
                     int(y[i]), int(mate[i]), int(y[i] * sgn[i]), int(graded_white[i]),
                     "" if mate[i] else int(y[i] - xc[i]), "" if mate[i] else int(y[i] - xr[i]), round(float(w[i]), 3)])
    with open(os.path.join(sp, "spot-check.csv"), "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(cols)
        wr.writerows(rows)
    np.savez(os.path.join(sp, "spot-check.npz"), source=src.astype(np.uint8), phase=phase.astype(np.uint8),
             band=band.astype(np.uint8), pieces=pcs.astype(np.uint8), fen=np.array(fens), raw_label_stm=xr,
             calibrated_label_stm=xc, sf19_stm=y, sf19_mate=mate, population_weight=w,
             pilot_index=z["out_index"], raw_file_index=z["raw_index"], calibrated_record=cal, raw_record=raw)
    with open(os.path.join(sp, "g3-spot-check.json"), "w") as f:
        json.dump(R, f, indent=1)

    o = R["overall"]
    print("grading:", R["grading"], "| invalid FENs:", len(invalid))
    print("gate:", R["gate"])
    for lab, d in [("overall", o)] + [(k, v) for k, v in R["by_source"].items()]:
        for est in ("population", "sample"):
            m = d[est]
            print(f"{lab[:26]:26s} {est:10s} n {m['n']:4d} mates {m['n_sf19_mate']} MAE {m['mae']} med {m['median_abs']} "
                  f"bias {m['bias_sf19_minus_label']} r {m['pearson']} slope {m['ols_slope_sf19_on_label']} "
                  f">100 {m['share_abs_residual_gt100']} >300 {m['share_abs_residual_gt300']} |dp| {m['mean_abs_dp']}")
    print("raw labels:", {k: (v["population"]["mae"], v["sample"]["mae"]) for k, v in
                          [("overall", R["overall_raw_label"])] + [(k, v["raw_label"]) for k, v in R["by_source"].items()]})
    print("bootstrap:", R["bootstrap_95"])


if __name__ == "__main__":
    main()

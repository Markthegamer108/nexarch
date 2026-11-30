#!/usr/bin/env python3
"""G3 step 4: calibration anomaly census over all 100M calibrated pilot labels (read-only, no refit).

usage: g3_anomalies.py G3_DIR CALIB_DIR T80_CALIBRATION

For each source and its accepted calibration table (side-to-move view):
- extrapolation: labels beyond the table (np.interp holds the end value) and labels on the logit-linear
  extrapolated end segments (between the last graded bin centre and the table end; analyze_calibration.py
  inserts exactly one such point at each end when the graded bins do not reach the file's label range);
- plateaus: runs of equal p in the table (PAVA pooling); every label in a run maps to one calibrated value;
- saturation: records whose calibrated label is the top or bottom plateau / end value;
- zero shift: what raw 0 maps to, and the sign changes it causes;
- the T80 calibration's end values, for comparison only (it is not applied here).
Writes G3_DIR/g3-anomalies.json.
"""
import json
import math
import os
import sys

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
SOURCES = {"wrongIsRight_nodes5000pv2": "pilot-wrongIsRight-60M.calibrated.bin",
           "nodes5000pv2_UHO": "pilot-nodes5000-40M.calibrated.bin"}


def cp(p):
    p = min(0.999, max(0.001, p))
    return int(round(400 * math.log(p / (1 - p))))


def main():
    g3, cdir, t80 = sys.argv[1], sys.argv[2], sys.argv[3]
    R = {"sources": {}}
    for name, fname in SOURCES.items():
        tab = json.load(open(os.path.join(cdir, f"calibration-{name}.json")))
        x, p = np.array(tab["x_cp_stm"]), np.array(tab["p_stm"])
        inserted = len(x) - tab["bins_with_data"]
        assert inserted == 2 and x[0] == tab["x_range"][0] and x[-1] == tab["x_range"][1]
        z = np.load(os.path.join(g3, f"scores-{name}.npz"))
        stm = np.asarray(np.memmap(os.path.join(g3, fname), RECORD, "r")["stm"])
        sg = np.where(stm == 0, 1, -1).astype(np.int64)
        xr = z["raw_white"].astype(np.int64) * sg
        xc = z["calibrated_white"].astype(np.int64) * sg
        n = len(xr)
        d = {"records": n, "table_points": len(x), "graded_bins": tab["bins_with_data"],
             "calibrated_range": [int(xc.min()), int(xc.max())]}
        d["beyond_table"] = {"below": int((xr < x[0]).sum()), "above": int((xr > x[-1]).sum())}
        d["extrapolated_segments"] = {
            "low": {"raw_interval": [float(x[0]), float(x[1])], "cal_interval": [cp(p[0]), cp(p[1])],
                    "records": int(((xr >= x[0]) & (xr < x[1])).sum())},
            "high": {"raw_interval": [float(x[-2]), float(x[-1])], "cal_interval": [cp(p[-2]), cp(p[-1])],
                     "records": int(((xr > x[-2]) & (xr <= x[-1])).sum())}}
        ext = int(((xr < x[1]) | (xr > x[-2])).sum())
        d["extrapolated_total_incl_beyond"] = {"records": ext, "share": round(ext / n, 8)}
        runs, i = [], 0
        while i < len(p):
            j = i
            while j + 1 < len(p) and p[j + 1] == p[i]:
                j += 1
            if j > i:
                lo = -np.inf if i == 0 else x[i]
                hi = np.inf if j == len(p) - 1 else x[j]
                m = (xr >= lo) & (xr <= hi)
                runs.append({"raw_interval": [float(x[i]), float(x[j])], "extends_to_table_end": bool(i == 0 or j == len(p) - 1),
                             "p": float(p[i]), "calibrated": cp(p[i]), "records": int(m.sum()), "share": round(float(m.mean()), 6)})
            i = j + 1
        d["plateaus"] = runs
        top, bot = int(xc.max()), int(xc.min())
        d["saturation"] = {"at_max_calibrated": {"value": top, "records": int((xc == top).sum())},
                           "at_min_calibrated": {"value": bot, "records": int((xc == bot).sum())},
                           "abs_cal_ge_900": int((np.abs(xc) >= 900).sum()),
                           "raw_abs_ge_1500": int((np.abs(xr) >= 1500).sum()),
                           "raw_abs_ge_1500_cal_range": [int(xc[np.abs(xr) >= 1500].min()), int(xc[np.abs(xr) >= 1500].max())] if (np.abs(xr) >= 1500).any() else None}
        z0 = cp(float(np.interp(0.0, x, p)))
        flip = (xr != 0) & (np.sign(xr) != np.sign(xc))
        d["zero_shift"] = {"raw_0_maps_to": z0, "raw_zero_records": int((xr == 0).sum()),
                           "sign_changes_nonzero_raw": int(flip.sum()),
                           "sign_change_raw_interval": [int(xr[flip].min()), int(xr[flip].max())] if flip.any() else None,
                           "sign_change_cal_interval": [int(xc[flip].min()), int(xc[flip].max())] if flip.any() else None}
        d["mean_stm"] = {"raw": round(float(xr.mean()), 3), "calibrated": round(float(xc.mean()), 3)}
        R["sources"][name] = d
        print(name, json.dumps(d))
    t = json.load(open(t80))
    R["t80_calibration_reference"] = {"file": t80, "points": len(t["x_cp_stm"]),
                                      "x_ends": [t["x_cp_stm"][0], t["x_cp_stm"][-1]],
                                      "p_ends": [t["p_stm"][0], t["p_stm"][-1]],
                                      "calibrated_ends": [cp(t["p_stm"][0]), cp(t["p_stm"][-1])],
                                      "note": "comparison only; the T80 calibration is not applied to the pilot"}
    print("T80 reference:", R["t80_calibration_reference"])
    with open(os.path.join(g3, "g3-anomalies.json"), "w") as f:
        json.dump(R, f, indent=1)


if __name__ == "__main__":
    main()

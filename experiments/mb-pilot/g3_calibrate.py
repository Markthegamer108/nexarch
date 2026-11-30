#!/usr/bin/env python3
"""G3 step 1: apply the accepted per-file calibrations to the G2 pilot outputs and check the result.

usage: g3_calibrate.py G2_FINAL_DIR CALIB_DIR OUT_DIR

Per source:
1. Verify the G2 output and the calibration file against their recorded SHA-256.
2. Copy the G2 output (it is never modified), verify the copy, and run the unchanged pipeline tool
   `tools/rescale_scores.py --calibration <file> <copy>` on the copy. No refit, no change of method.
3. Check every record:
   - all non-score bytes are identical to the raw record;
   - an independent re-implementation of the tool's formula reproduces every calibrated score exactly
     (stm view: p = clip(interp(raw, x_cp_stm, p_stm), 0.001, 0.999); cal = round(400 ln(p / (1 - p))));
   - non-finite intermediates, int16 range, the p-clip bound (|cal| = 2763), labels outside the calibration
     table (np.interp holds the end value there), sign changes, monotonicity of the mapping.
4. Distributions (side-to-move view) of raw and calibrated labels, per source and combined.
Writes the calibrated copies, paired raw/calibrated scores (scores-<source>.npz) and g3-calibration.json.
"""
import json
import math
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from g2_common import RECORD, Monitor, sha256  # noqa: E402

SRC = {
    "wrongIsRight_nodes5000pv2": {
        "input": "pilot-wrongIsRight-60M.bin",
        "input_sha256": "61defe7255745440f93b0eb3dc8770aabfe8075e4411d04f8023e19869c6818b",
        "calibration": "calibration-wrongIsRight_nodes5000pv2.json",
        "calibration_sha256": "b5b9ba040dfd9737b58a3eac5b6120055dcf45159de91ff4843bffb263bf4cbf",
        "output": "pilot-wrongIsRight-60M.calibrated.bin"},
    "nodes5000pv2_UHO": {
        "input": "pilot-nodes5000-40M.bin",
        "input_sha256": "198feea8f59019ca70a62fe0378e9c493fb3e544109f7d4350dae0858f7143d6",
        "calibration": "calibration-nodes5000pv2_UHO.json",
        "calibration_sha256": "9b8707e7413be20a286a098496cc340f81ab4e8682518c7b95415691918e98af",
        "output": "pilot-nodes5000-40M.calibrated.bin"},
}
CHUNK = 4_000_000
PCTS = (0.1, 1, 5, 25, 50, 75, 95, 99, 99.9)
CLIP = int(round(400 * math.log(0.999 / 0.001)))  # 2763
MATE_RAW = 10_000  # raw converter cp at or above this would be a mate-encoded binpack score
REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")


def dist(s):
    s = s.astype(np.int64)
    a = np.abs(s)
    pv = np.percentile(s, PCTS)
    av = np.percentile(a, (50, 90, 99, 99.9))
    return {"n": int(len(s)), "mean": round(float(s.mean()), 3), "std": round(float(s.std()), 3),
            "min": int(s.min()), "max": int(s.max()),
            "percentiles": {str(p): float(v) for p, v in zip(PCTS, pv)},
            "abs_percentiles": {str(p): float(v) for p, v in zip((50, 90, 99, 99.9), av)},
            "draw_band_le20": round(float((a <= 20).mean()), 6), "draw_band_le50": round(float((a <= 50).mean()), 6),
            "draw_band_le100": round(float((a <= 100).mean()), 6),
            "ge500": round(float((a >= 500).mean()), 6), "ge1000": round(float((a >= 1000).mean()), 6),
            "ge2000": round(float((a >= 2000).mean()), 6), "at_clip_2763": int((a == CLIP).sum()),
            "mate_encoded_ge10000": int((a >= MATE_RAW).sum()), "zero": int((s == 0).sum())}


def main():
    g2, cdir, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    mon = Monitor()
    R = {"clip_bound": CLIP, "sources": {}}
    pooled = {"raw": [], "cal": [], "result_draw": 0, "n": 0}
    for name, cfg in SRC.items():
        t = time.time()
        src, calp, dst = os.path.join(g2, cfg["input"]), os.path.join(cdir, cfg["calibration"]), os.path.join(out, cfg["output"])
        info = {"input": src, "calibration": calp, "output": dst}
        info["input_sha256_ok"] = sha256(src) == cfg["input_sha256"]
        info["calibration_sha256_ok"] = sha256(calp) == cfg["calibration_sha256"]
        if not (info["input_sha256_ok"] and info["calibration_sha256_ok"]):
            raise SystemExit(f"{name}: input or calibration hash mismatch: {info}")
        if os.path.exists(dst + ".rescaled"):
            raise SystemExit(f"{dst} is already rescaled; refusing to rescale twice")
        shutil.copyfile(src, dst)
        info["copy_sha256_ok"] = sha256(dst) == cfg["input_sha256"]
        cmd = [os.path.join(REPO, ".venv", "bin", "python"), os.path.join(REPO, "tools", "rescale_scores.py"),
               "--calibration", calp, dst]
        r = subprocess.run(cmd, capture_output=True, text=True)
        info["tool_command"] = " ".join(["tools/rescale_scores.py", "--calibration", calp, dst])
        info["tool_stdout"] = r.stdout.strip()
        info["tool_returncode"] = r.returncode
        if r.returncode:
            raise SystemExit(f"{name}: rescale_scores.py failed: {r.stderr}")
        info["marker"] = open(dst + ".rescaled").read().strip()
        cal = json.load(open(calp))
        xp, fp = np.array(cal["x_cp_stm"], np.float64), np.array(cal["p_stm"], np.float64)
        raw_mm, cal_mm = np.memmap(src, RECORD, "r"), np.memmap(dst, RECORD, "r")
        n = len(raw_mm)
        raw_w = np.empty(n, np.int16)
        cal_w = np.empty(n, np.int16)
        stm = np.empty(n, np.uint8)
        pcs = np.empty(n, np.uint8)
        c = {k: 0 for k in ("nonscore_byte_mismatch_records", "formula_mismatch_records", "nonfinite",
                            "below_table", "above_table", "p_clipped_low", "p_clipped_high",
                            "sign_change_raw_ge30", "sign_change_raw_nonzero", "result_draw")}
        for lo in range(0, n, CHUNK):
            a = np.asarray(raw_mm[lo:lo + CHUNK])
            b = np.asarray(cal_mm[lo:lo + CHUNK])
            ab, bb = a.view(np.uint8).reshape(-1, 32), b.view(np.uint8).reshape(-1, 32)
            c["nonscore_byte_mismatch_records"] += int(((ab[:, :24] != bb[:, :24]).any(1) | (ab[:, 26:] != bb[:, 26:]).any(1)).sum())
            sign = np.where(a["stm"] == 0, 1.0, -1.0)
            x = a["score"].astype(np.float64) * sign
            with np.errstate(all="ignore"):
                p0 = np.interp(x, xp, fp)
                p = np.clip(p0, 0.001, 0.999)
                v = 400 * np.log(p / (1 - p)) * sign
            c["nonfinite"] += int((~np.isfinite(p0) | ~np.isfinite(v)).sum())
            c["formula_mismatch_records"] += int((np.round(v).astype(np.int16) != b["score"]).sum())
            c["below_table"] += int((x < xp[0]).sum())
            c["above_table"] += int((x > xp[-1]).sum())
            c["p_clipped_low"] += int((p0 < 0.001).sum())
            c["p_clipped_high"] += int((p0 > 0.999).sum())
            xs, cs = x, b["score"].astype(np.float64) * sign
            c["sign_change_raw_ge30"] += int(((np.abs(xs) >= 30) & (np.sign(xs) != np.sign(cs))).sum())
            c["sign_change_raw_nonzero"] += int(((xs != 0) & (np.sign(xs) != np.sign(cs))).sum())
            c["result_draw"] += int((a["result"] == 1).sum())
            sl = slice(lo, lo + len(a))
            raw_w[sl], cal_w[sl], stm[sl] = a["score"], b["score"], a["stm"]
            pcs[sl] = np.bitwise_count(a["occ"])
        info["checks"] = c
        info["all_records_valid"] = (c["nonscore_byte_mismatch_records"] == 0 and c["formula_mismatch_records"] == 0
                                     and c["nonfinite"] == 0)
        sgn = np.where(stm == 0, 1, -1).astype(np.int16)
        raw_s, cal_s = raw_w * sgn, cal_w * sgn
        grid = np.arange(int(raw_s.min()), int(raw_s.max()) + 1, dtype=np.float64)
        gp = np.clip(np.interp(grid, xp, fp), 0.001, 0.999)
        gmap = np.round(400 * np.log(gp / (1 - gp)))
        info["mapping"] = {"table_points": len(xp), "table_x": [float(xp[0]), float(xp[-1])],
                           "table_p": [float(fp[0]), float(fp[-1])],
                           "calibrated_range": [int(gmap.min()), int(gmap.max())],
                           "monotone_non_decreasing": bool((np.diff(gmap) >= 0).all()),
                           "raw_zero_maps_to": int(np.round(400 * math.log(float(np.interp(0.0, xp, fp)) / (1 - float(np.interp(0.0, xp, fp))))))}
        info["raw_stm"] = dist(raw_s)
        info["calibrated_stm"] = dist(cal_s)
        info["result_draw_share"] = round(c["result_draw"] / n, 6)
        ph = {}
        for nm, lo_, hi_ in (("middlegame_ge21", 21, 32), ("late_middlegame_11_20", 11, 20), ("endgame_le10", 2, 10)):
            m = (pcs >= lo_) & (pcs <= hi_)
            ac = np.abs(cal_s[m].astype(np.int64))
            ph[nm] = {"share": round(float(m.mean()), 6), "cal_abs_mean": round(float(ac.mean()), 2),
                      "cal_draw_band_le50": round(float((ac <= 50).mean()), 6), "cal_ge500": round(float((ac >= 500).mean()), 6)}
        info["by_phase"] = ph
        np.savez(os.path.join(out, f"scores-{name}.npz"), raw_white=raw_w, calibrated_white=cal_w)
        info["paired_scores"] = os.path.join(out, f"scores-{name}.npz")
        info["output_sha256"] = sha256(dst)
        info["paired_scores_sha256"] = sha256(info["paired_scores"])
        info["seconds"] = round(time.time() - t, 1)
        pooled["raw"].append(raw_s)
        pooled["cal"].append(cal_s)
        pooled["result_draw"] += c["result_draw"]
        pooled["n"] += n
        R["sources"][name] = info
        print(f"{name}: valid {info['all_records_valid']} checks {c} seconds {info['seconds']}", flush=True)
    R["combined"] = {"raw_stm": dist(np.concatenate(pooled["raw"])), "calibrated_stm": dist(np.concatenate(pooled["cal"])),
                     "result_draw_share": round(pooled["result_draw"] / pooled["n"], 6)}
    R["seconds"] = round(time.time() - t0, 1)
    R["memory"] = mon.stop()
    with open(os.path.join(out, "g3-calibration.json"), "w") as f:
        json.dump(R, f, indent=1)
    print(json.dumps({k: R[k] for k in ("clip_bound", "seconds")}), flush=True)


if __name__ == "__main__":
    main()

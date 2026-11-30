#!/usr/bin/env python3
"""G3 step 2: draw the stratified 1,000-position SF19 spot-check sample from the calibrated pilot files.

usage: g3_spot_select.py G3_DIR G2_FINAL_DIR CALIB_DIR G1_DIR AUDIT_SAMPLE_LOG [SEED]

Design (fixed before grading):
- 600 wrongIsRight + 400 nodes5000 (the pilot's 60/40 split).
- 9 strata per source = 3 phases x 3 score bands.
  Phase by piece count: middlegame >= 21, late middlegame 11-20, endgame <= 10 (kings included).
  Band by |calibrated label|: near-level <= 50 cp, 51-300 cp, > 300 cp.
- Equal allocation inside a source (66-67 / 44-45 per stratum); uniform draw without replacement inside a
  stratum (numpy default_rng(SEED + source number)). The stratum population counts are recorded so the
  metrics can be re-weighted to the real distribution of the 100M positions.
Independence from the 30,000-position SF19 calibration set (experiments/mb-calibration/calib-*.bin):
  (a) The calibration positions were sampled from the master-binpacks audit ranges (eight 4 MiB ranges at
      (2k+1)/16 of each file, offsets in the audit's sample_mb.log). The overlap of every pilot range with every
      audit range is recomputed here from g1-manifest.json and topup-manifest.json. No G1 range overlaps an
      audit range; the two wrongIsRight top-up ranges start exactly at audit ranges r0 and r7, so every record
      converted from the top-up (raw index >= 61,230,159 of wrongIsRight-raw.bin, verified record by record)
      is excluded.
  (b) No candidate whose canonical position equals any of the 30,000 calibration positions (full canonical
      words; all three calibrated files, including data_pv-2).
Writes spot/spot.bin (the 1,000 calibrated records, the grader's input), spot/spot-index.npz and
spot/spot-selection.json.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from g2_common import RECORD, canonical, sha256  # noqa: E402

# name, calibrated file, G2 raw-order file, quota, first excluded raw index (top-up) or None
SOURCES = [("wrongIsRight_nodes5000pv2", "pilot-wrongIsRight-60M.calibrated.bin", "pilot-wrongIsRight-60M.bin",
            600, 61_230_159),
           ("nodes5000pv2_UHO", "pilot-nodes5000-40M.calibrated.bin", "pilot-nodes5000-40M.bin", 400, None)]
PHASES = ["middlegame_ge21", "late_middlegame_11_20", "endgame_le10"]
BANDS = ["near_level_le50", "51_300", "gt300"]
CALIB = ["calib-wrongIsRight_nodes5000pv2.bin", "calib-data_pv-2_diff-100_nodes-5000.bin", "calib-nodes5000pv2_UHO.bin"]
CHUNK = 4_000_000


def keybytes(rec):
    w0, w1, w2, st, _, _ = canonical(rec)
    return [w0[i].tobytes() + w1[i].tobytes() + w2[i].tobytes() + bytes([int(st[i])]) for i in range(len(rec))]


def phase_band(rec):
    pcs = np.bitwise_count(np.ascontiguousarray(rec["occ"]))
    phase = np.where(pcs >= 21, 0, np.where(pcs >= 11, 1, 2))
    a = np.abs(rec["score"].astype(np.int64))  # |label| is the same from either side
    band = np.where(a <= 50, 0, np.where(a <= 300, 1, 2))
    return phase, band, pcs


def kept(summary):
    return int(re.search(r"(\d+) kept", summary).group(1))


def range_independence(g1_dir, audit_log):
    pat = re.compile(r"^(\S+) r(\d+) size (\d+) offset (\d+): (\{.*\})$")
    audit = {}
    for line in open(audit_log):
        m = pat.match(line.strip())
        if m:
            audit.setdefault(m.group(1), []).append({"k": int(m.group(2)), "offset": int(m.group(4)),
                                                     "bytes": json.loads(m.group(5))["range_bytes"]})
    g1 = json.load(open(os.path.join(g1_dir, "g1-manifest.json")))
    top = json.load(open(os.path.join(g1_dir, "topup-manifest.json")))
    out = {}
    for name, f in g1["files"].items():
        pilot = [("g1", r["k"], r["offset"], r["bytes"]) for r in f["ranges"]]
        if top["name"] == name:
            pilot += [("topup", i, r["offset"], r["bytes"]) for i, r in enumerate(top["ranges"])]
        overl, gaps = [], []
        for kind, k, a, la in pilot:
            for r in audit[name]:
                b, lb = r["offset"], r["bytes"]
                if a < b + lb and b < a + la:
                    overl.append({"pilot_range": f"{kind}{k}", "pilot_offset": a, "audit_range": f"r{r['k']}",
                                  "audit_offset": b, "overlap_bytes": min(a + la, b + lb) - max(a, b)})
                elif kind == "g1":
                    gaps.append(max(b - (a + la), a - (b + lb)))
        d = {"audit_ranges": len(audit[name]), "pilot_ranges": len(pilot), "overlaps": overl,
             "min_gap_g1_to_audit_bytes": min(gaps)}
        d["g1_overlaps"] = sum(1 for o in overl if o["pilot_range"].startswith("g1"))
        if top["name"] == name:
            g1_kept = kept(f["combined_conversion"]["summary"])
            top_kept = [kept(r["conversion"]["summary"]) for r in top["ranges"]]
            d["raw_index_boundary"] = {"g1_kept": g1_kept, "topup_kept": top_kept,
                                       "combined_kept": kept(top["combined_after"]["conversion"]["summary"]),
                                       "first_topup_raw_index": g1_kept,
                                       "consistent": g1_kept + sum(top_kept) == kept(top["combined_after"]["conversion"]["summary"])}
        out[name] = d
    return out


def main():
    g3, g2, cdir, g1_dir, audit_log = sys.argv[1:6]
    seed = int(sys.argv[6]) if len(sys.argv) > 6 else 20261130
    sdir = os.path.join(g3, "spot")
    os.makedirs(sdir, exist_ok=True)
    indep = range_independence(g1_dir, audit_log)
    for name, quota_unused in ((s[0], s[3]) for s in SOURCES):
        exp_top = 2 if name == "wrongIsRight_nodes5000pv2" else 0
        if indep[name]["g1_overlaps"] != 0 or len(indep[name]["overlaps"]) != exp_top:
            raise SystemExit(f"unexpected range overlap for {name}: {indep[name]['overlaps']}")
    if indep["wrongIsRight_nodes5000pv2"]["raw_index_boundary"]["first_topup_raw_index"] != SOURCES[0][4] or \
            not indep["wrongIsRight_nodes5000pv2"]["raw_index_boundary"]["consistent"]:
        raise SystemExit("top-up raw index boundary does not match the manifests")
    calset = set()
    calib_info = {}
    for f in CALIB:
        p = os.path.join(cdir, f)
        rec = np.fromfile(p, dtype=RECORD)
        calset.update(keybytes(rec))
        calib_info[f] = {"records": int(len(rec)), "sha256": sha256(p)}
    info = {"seed": seed, "design": {"quota": {s[0]: s[3] for s in SOURCES}, "phases": PHASES, "bands": BANDS,
                                     "phase_rule": "pieces >= 21 / 11-20 / <= 10 (kings included)",
                                     "band_rule": "|calibrated label| <= 50 / 51-300 / > 300 cp"},
            "calibration_set": calib_info, "calibration_set_distinct_positions": len(calset),
            "range_independence": indep, "sources": {}}
    out_cal, out_raw = [], []
    cols = {k: [] for k in ("source", "out_index", "raw_index", "phase", "band")}
    for si, (name, fname, rawname, quota, topup_from) in enumerate(SOURCES):
        mm = np.memmap(os.path.join(g3, fname), RECORD, "r")
        rawmm = np.memmap(os.path.join(g2, rawname), RECORD, "r")
        raw_idx = np.load(os.path.join(g2, f"selected-idx-{name}.npy"))
        assert len(raw_idx) == len(mm) == len(rawmm)
        strata = np.empty(len(mm), np.uint8)
        for lo in range(0, len(mm), CHUNK):
            ph, bd, _ = phase_band(np.asarray(mm[lo:lo + CHUNK]))
            strata[lo:lo + CHUNK] = ph * 3 + bd
        excl = (raw_idx >= topup_from) if topup_from is not None else np.zeros(len(mm), bool)
        pop = np.bincount(strata, minlength=9)
        pop_elig = np.bincount(strata[~excl], minlength=9)
        base, extra = divmod(quota, 9)
        quotas = [base + (1 if k < extra else 0) for k in range(9)]
        rng = np.random.default_rng(seed + si)
        rejected = 0
        chosen = []
        for k in range(9):
            elig = np.flatnonzero((strata == k) & ~excl)
            cand = rng.choice(elig, min(len(elig), quotas[k] + 500), replace=False)
            srt = np.sort(cand)
            kb_sorted = keybytes(np.asarray(mm[srt]))
            rank = np.searchsorted(srt, cand)
            take = []
            for c, r in zip(cand, rank):
                if kb_sorted[r] in calset:
                    rejected += 1
                    continue
                take.append(int(c))
                if len(take) == quotas[k]:
                    break
            if len(take) < quotas[k]:
                raise SystemExit(f"{name} stratum {k}: only {len(take)} eligible positions for quota {quotas[k]}")
            chosen += take
        ci = np.sort(np.array(chosen, np.int64))
        cal_rec, raw_rec = np.asarray(mm[ci]), np.asarray(rawmm[ci])
        cb, rb = cal_rec.view(np.uint8).reshape(-1, 32), raw_rec.view(np.uint8).reshape(-1, 32)
        assert not ((cb[:, :24] != rb[:, :24]).any() or (cb[:, 26:] != rb[:, 26:]).any())
        ph, bd, _ = phase_band(cal_rec)
        out_cal.append(cal_rec)
        out_raw.append(raw_rec)
        cols["source"] += [si] * len(ci)
        cols["out_index"] += ci.tolist()
        cols["raw_index"] += raw_idx[ci].tolist()
        cols["phase"] += ph.tolist()
        cols["band"] += bd.tolist()
        info["sources"][name] = {"calibrated_file": os.path.join(g3, fname), "raw_order_file": os.path.join(g2, rawname),
                                 "records": int(len(mm)), "quota": quota, "seed": seed + si,
                                 "strata": [f"{PHASES[k // 3]}/{BANDS[k % 3]}" for k in range(9)],
                                 "quota_by_stratum": quotas,
                                 "population_by_stratum": [int(x) for x in pop],
                                 "eligible_by_stratum": [int(x) for x in pop_elig],
                                 "excluded_topup_records": int(excl.sum()),
                                 "candidates_rejected_as_calibration_positions": rejected,
                                 "max_raw_index_selected": int(raw_idx[ci].max())}
    cal = np.concatenate(out_cal)
    raw = np.concatenate(out_raw)
    cal.tofile(os.path.join(sdir, "spot.bin"))
    np.savez(os.path.join(sdir, "spot-index.npz"), source=np.array(cols["source"], np.uint8),
             out_index=np.array(cols["out_index"], np.int64), raw_index=np.array(cols["raw_index"], np.int64),
             phase=np.array(cols["phase"], np.uint8), band=np.array(cols["band"], np.uint8),
             calibrated=cal, raw=raw)
    kb = keybytes(cal)
    info["checks"] = {"positions": len(kb), "distinct_positions": len(set(kb)),
                      "overlap_with_calibration_set": sum(1 for k in kb if k in calset),
                      "wrongIsRight_topup_records_selected": int(sum(1 for s, r in zip(cols["source"], cols["raw_index"])
                                                                    if s == 0 and r >= SOURCES[0][4]))}
    info["spot_bin"] = os.path.join(sdir, "spot.bin")
    info["spot_bin_sha256"] = sha256(info["spot_bin"])
    info["spot_index"] = os.path.join(sdir, "spot-index.npz")
    info["spot_index_sha256"] = sha256(info["spot_index"])
    with open(os.path.join(sdir, "spot-selection.json"), "w") as f:
        json.dump(info, f, indent=1)
    print(json.dumps({k: info[k] for k in ("checks", "calibration_set_distinct_positions")}, indent=1))
    for name, d in info["sources"].items():
        print(name, "quota", d["quota_by_stratum"], "population", d["population_by_stratum"],
              "excluded top-up", d["excluded_topup_records"], "rejected", d["candidates_rejected_as_calibration_positions"])
    for name, d in indep.items():
        print(name, "overlaps", [(o["pilot_range"], o["audit_range"], o["overlap_bytes"]) for o in d["overlaps"]],
              "min G1-audit gap", d["min_gap_g1_to_audit_bytes"], d.get("raw_index_boundary", ""))
    c = info["checks"]
    if c["distinct_positions"] != 1000 or c["overlap_with_calibration_set"] or c["wrongIsRight_topup_records_selected"]:
        raise SystemExit("spot-check sample failed its checks")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""G4 verification: check the pilot mixture manifest against the actual files.

usage: g4_verify.py REPO_DIR MANIFEST_JSON OUT_JSON

Independent of g4_manifest.py and of the G2/G3 code: it reads only the manifest and the files it names, with its
own record layout, padding mask and hashing. Read-only. Checks:
1. Mixture: exactly the two required shards and file names; 60,000,000 + 40,000,000 = 100,000,000 records;
   fractions exactly 3/5 and 2/5; bytes = 32 x records; mixture_id recomputes; the manifest file is read-only.
2. Pinned shards: size / 32 = records (no remainder, also via memmap); full SHA-256 equal to the manifest.
3. References: every object in the manifest with "path" and "sha256" exists, with equal byte size and SHA-256.
   Every earlier record named in "recorded_in" holds the same hash, git blobs equal the recorded HEAD blobs, and
   marker texts match. Unpinned documents exist.
4. Content lineage, over all 100M records:
   - shard bytes 0-23 and 26-31 equal the G2 output;
   - every calibrated score equals the pinned calibration applied to the G2 raw score, using the formula of
     tools/rescale_scores.py;
   - the paired-score file holds exactly the raw and calibrated scores;
   - the G2 output equals conversion_output[selected_idx], with strictly increasing indices.
5. Record validity: side to move 0/1; result 0/1/2; 2-32 pieces; unused piece nibbles zero; every score
   (side-to-move view) within the calibration's calibrated range.
6. Distinctness: all 100,000,000 canonical positions (placement + side to move) are compared exactly after a
   lexicographic sort, with no hashing. No position may occur twice, within or across the shards.
Writes OUT_JSON with every result and all_checks_pass; exits 0 only if every check passes, 1 otherwise.
"""
import hashlib
import json
import os
import resource
import sys
import time
from fractions import Fraction

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
REQUIRED = {"wrongIsRight_nodes5000pv2": ("pilot-wrongIsRight-60M.calibrated.bin", 60_000_000, Fraction(3, 5)),
            "nodes5000pv2_UHO": ("pilot-nodes5000-40M.calibrated.bin", 40_000_000, Fraction(2, 5))}
TOTAL = 100_000_000
ID_PREFIX = "nexarch-mb-pilot-mixture/1\n"
CHUNK = 4_000_000

# KEEP[k][j]: bits of piece byte j that hold one of the first k piece nibbles (byte j = nibbles 2j low, 2j+1 high)
KEEP = np.zeros((33, 16), np.uint8)
for _k in range(33):
    for _j in range(16):
        KEEP[_k, _j] = (0x0F if 2 * _j < _k else 0) | (0xF0 if 2 * _j + 1 < _k else 0)

_hash_cache = {}


def sha256(path, block=1 << 24):
    path = os.path.realpath(path)
    if path not in _hash_cache:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(block), b""):
                h.update(b)
        _hash_cache[path] = h.hexdigest()
    return _hash_cache[path]


def git_blob(path):
    data = open(path, "rb").read()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def walk(o, where=()):
    if isinstance(o, dict):
        if "path" in o and "sha256" in o:
            yield where, o
        for k, v in o.items():
            yield from walk(v, where + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from walk(v, where + (i,))


def main():
    repo, man_path, out = sys.argv[1:4]
    t0 = time.time()

    def ap(p):
        return p if os.path.isabs(p) else os.path.join(repo, p)

    jcache = {}

    def earlier(r):
        if "json_path" in r:
            if r["file"] not in jcache:
                jcache[r["file"]] = json.load(open(ap(r["file"])))
            d = jcache[r["file"]]
            for k in r["json_path"]:
                d = d[k]
            return d
        for line in open(ap(r["file"])):
            h, _, name = line.rstrip("\n").partition("  ")
            if name == r["sha256sums_name"]:
                return h
        return None

    M = json.load(open(man_path))
    R = {"manifest": man_path, "manifest_sha256": sha256(man_path), "mixture_id": M["mixture_id"], "checks": {},
         "details": {}, "info": {}}
    C, D = R["checks"], R["details"]
    C["manifest_read_only"] = (os.stat(man_path).st_mode & 0o222) == 0

    # 1. mixture as declared
    shards = M["shards"]
    C["exactly_the_two_required_shards"] = len(shards) == 2 and sorted(s["source"] for s in shards) == sorted(REQUIRED)
    C["shard_file_names_as_required"] = all(s["file"] == REQUIRED[s["source"]][0] == os.path.basename(s["path"]) for s in shards)
    C["declared_records_60M_and_40M"] = all(s["records"] == REQUIRED[s["source"]][1] for s in shards)
    tot = sum(s["records"] for s in shards)
    C["declared_total_exactly_100M"] = tot == TOTAL == M["mixture"]["total_records"]
    C["declared_fractions_exactly_3_5_and_2_5"] = all(
        Fraction(s["records"], tot) == REQUIRED[s["source"]][2] == Fraction(M["mixture"]["split"][s["source"]]["fraction"])
        == Fraction(s["fraction_of_mixture"]) for s in shards)
    C["declared_bytes_equal_32_x_records"] = all(s["bytes"] == 32 * s["records"] for s in shards) and \
        M["mixture"]["total_bytes"] == 32 * TOTAL
    idstr = ID_PREFIX + "".join(f"{s['source']} {s['records']} {s['sha256']}\n" for s in shards)
    C["mixture_id_recomputes"] = hashlib.sha256(idstr.encode()).hexdigest() == M["mixture_id"]

    # 2. the actual pinned files
    actual = {}
    for s in shards:
        p = ap(s["path"])
        size = os.path.getsize(p)
        n_size = size // 32 if size % 32 == 0 else None
        n_mm = len(np.memmap(p, RECORD, "r"))
        h = sha256(p)
        st = os.stat(p)
        actual[s["source"]] = n_size
        D[f"shard_{s['source']}"] = {"path": p, "bytes": size, "records_from_size": n_size, "records_memmap": n_mm,
                                     "sha256": h}
        C[f"{s['source']}_sha256_matches"] = h == s["sha256"]
        C[f"{s['source']}_record_count_matches"] = n_size == n_mm == s["records"] == REQUIRED[s["source"]][1]
        R["info"][f"{s['source']}_inode_and_mode_unchanged"] = (st.st_ino == s["observed_stat"]["inode"]
                                                               and oct(st.st_mode & 0o777) == s["observed_stat"]["mode"])
    atot = sum(v or 0 for v in actual.values())
    C["actual_total_exactly_100M"] = atot == TOTAL
    C["actual_fractions_exactly_60_40"] = all(Fraction(actual[k] or 0, atot) == REQUIRED[k][2] for k in REQUIRED)

    # 3. every referenced artifact
    refs = list(walk(M))
    fails = {"missing": [], "size": [], "sha256": [], "earlier_record": [], "git_blob": [], "text": []}
    n_earlier = n_first = 0
    for where, d in refs:
        p = ap(d["path"])
        label = "/".join(map(str, where))
        if not os.path.isfile(p):
            fails["missing"].append(label)
            continue
        if "bytes" in d and os.path.getsize(p) != d["bytes"]:
            fails["size"].append(label)
        if sha256(p) != d["sha256"]:
            fails["sha256"].append(label)
        for r in d.get("recorded_in", []):
            n_earlier += 1
            if earlier(r) != d["sha256"]:
                fails["earlier_record"].append(f"{label} <- {r}")
        n_first += d.get("first_recorded") == "G4"
        if "git_blob_HEAD" in d and git_blob(p) != d["git_blob_HEAD"]:
            fails["git_blob"].append(label)
        if "text" in d and open(p).read().rstrip("\n") != d["text"]:
            fails["text"].append(label)
    D["references"] = {"objects_with_path_and_sha256": len(refs), "distinct_files": len({os.path.realpath(ap(d["path"])) for _, d in refs}),
                       "earlier_records_checked": n_earlier, "first_recorded_in_G4": n_first,
                       "bytes_hashed": sum(os.path.getsize(p) for p in _hash_cache), "failures": fails}
    C["all_referenced_artifacts_exist"] = not fails["missing"]
    C["all_referenced_sizes_match"] = not fails["size"]
    C["all_referenced_sha256_match"] = not fails["sha256"]
    C["all_earlier_records_agree"] = not fails["earlier_record"]
    C["all_git_blobs_match"] = not fails["git_blob"]
    C["all_marker_texts_match"] = not fails["text"]
    C["unpinned_documents_exist"] = all(os.path.isfile(ap(u["document"])) for u in M["unpinned_documents"])

    # 4-5. content lineage and record validity, all records; collect canonical words for 6
    occ = np.empty(TOTAL, np.uint64)
    w1 = np.empty(TOTAL, np.uint64)
    w2 = np.empty(TOTAL, np.uint64)
    stv = np.empty(TOTAL, np.uint8)
    off = 0
    bounds = []
    for s in shards:
        name = s["source"]
        shard = np.memmap(ap(s["path"]), RECORD, "r")
        g2 = np.memmap(ap(s["lineage"]["g2_output"]["path"]), RECORD, "r")
        raw = np.memmap(ap(s["provenance"]["conversion_output"]["path"]), RECORD, "r")
        idx = np.load(ap(s["lineage"]["selected_idx"]["path"]), mmap_mode="r")
        z = np.load(ap(s["lineage"]["paired_scores"]["path"]))
        zr, zc = z["raw_white"], z["calibrated_white"]
        tab = json.load(open(ap(s["calibration"]["table"]["path"])))
        xp, fp = np.array(tab["x_cp_stm"], np.float64), np.array(tab["p_stm"], np.float64)
        lo_c, hi_c = s["calibration"]["applied"]["calibrated_range_cp_stm"]
        n = len(shard)
        c = {k: 0 for k in ("lengths_differ", "nonscore_bytes_differ_from_g2_output", "calibrated_score_differs_from_formula",
                            "paired_raw_differs", "paired_calibrated_differs", "selected_idx_not_strictly_increasing",
                            "selected_idx_out_of_range", "g2_output_differs_from_conversion_output", "stm_not_0_or_1",
                            "result_not_0_1_2", "pieces_outside_2_to_32", "unused_nibbles_nonzero",
                            "score_outside_calibrated_range")}
        c["lengths_differ"] = int(not (len(g2) == n == len(idx) == len(zr) == len(zc) == s["records"]))
        c["marker_names_calibration_source"] = open(ap(s["calibration"]["applied"]["marker"]["path"])).read().rstrip("\n") == tab["source"]
        prev = -1
        for lo in range(0, n, CHUNK):
            hi = min(n, lo + CHUNK)
            a, b = np.asarray(shard[lo:hi]), np.asarray(g2[lo:hi])
            ix = np.asarray(idx[lo:hi]).astype(np.int64)
            ab, bb = a.view(np.uint8).reshape(-1, 32), b.view(np.uint8).reshape(-1, 32)
            c["nonscore_bytes_differ_from_g2_output"] += int(((ab[:, :24] != bb[:, :24]).any(1) | (ab[:, 26:] != bb[:, 26:]).any(1)).sum())
            sign = np.where(b["stm"] == 0, 1.0, -1.0)
            p = np.clip(np.interp(b["score"].astype(np.float64) * sign, xp, fp), 0.001, 0.999)
            want = np.round(400 * np.log(p / (1 - p)) * sign).astype(np.int16)
            c["calibrated_score_differs_from_formula"] += int((want != a["score"]).sum())
            c["paired_raw_differs"] += int((zr[lo:hi] != b["score"]).sum())
            c["paired_calibrated_differs"] += int((zc[lo:hi] != a["score"]).sum())
            c["selected_idx_not_strictly_increasing"] += int((np.diff(ix) <= 0).sum()) + int(ix[0] <= prev)
            prev = int(ix[-1])
            bad = (ix < 0) | (ix >= len(raw))
            c["selected_idx_out_of_range"] += int(bad.sum())
            rr = np.asarray(raw[np.where(bad, 0, ix)]).view(np.uint8).reshape(-1, 32)
            c["g2_output_differs_from_conversion_output"] += int((rr != bb).any(1).sum())
            k = np.bitwise_count(np.ascontiguousarray(a["occ"])).astype(np.int64)
            c["stm_not_0_or_1"] += int((a["stm"] > 1).sum())
            c["result_not_0_1_2"] += int((a["result"] > 2).sum())
            c["pieces_outside_2_to_32"] += int(((k < 2) | (k > 32)).sum())
            pcs = np.ascontiguousarray(a["pcs"])
            clean = pcs & KEEP[np.minimum(k, 32)]
            c["unused_nibbles_nonzero"] += int((clean != pcs).any(1).sum())
            s_stm = a["score"].astype(np.int64) * np.where(a["stm"] == 0, 1, -1)
            c["score_outside_calibrated_range"] += int(((s_stm < lo_c) | (s_stm > hi_c)).sum())
            sl = slice(off + lo, off + hi)
            occ[sl] = a["occ"]
            words = clean.view("<u8").reshape(-1, 2)
            w1[sl], w2[sl], stv[sl] = words[:, 0], words[:, 1], a["stm"]
        bounds.append((off, off + n))
        off += n
        D[f"content_{name}"] = c
        C[f"{name}_content_lineage_and_validity"] = c["marker_names_calibration_source"] and all(
            v == 0 for kk, v in c.items() if kk != "marker_names_calibration_source")
    C["content_covers_exactly_100M_records"] = off == TOTAL

    # 6. exact distinctness of all positions
    t = time.time()
    order = np.lexsort((stv, w2, w1, occ))
    eq = np.ones(TOTAL - 1, bool)
    for arr in (occ, w1, w2, stv):
        srt = arr[order]
        eq &= srt[1:] == srt[:-1]
        del srt
    dup = int(eq.sum())
    cross = 0
    if dup:
        i = np.flatnonzero(eq)
        cross = int(((order[i] < bounds[0][1]) != (order[i + 1] < bounds[0][1])).sum())
    D["distinctness"] = {"positions": TOTAL, "equal_adjacent_pairs_after_sort": dup, "of_which_across_shards": cross,
                         "seconds": round(time.time() - t, 1)}
    C["all_100M_positions_distinct"] = dup == 0

    R["all_checks_pass"] = all(C.values())
    R["seconds"] = round(time.time() - t0, 1)
    R["peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    with open(out, "w") as f:
        json.dump(R, f, indent=1)
    print(json.dumps({"all_checks_pass": R["all_checks_pass"], "checks": C, "references": {k: v for k, v in D["references"].items() if k != "failures"},
                      "failures": {k: v for k, v in fails.items() if v}, "distinctness": D["distinctness"],
                      "info": R["info"], "seconds": R["seconds"], "peak_rss_MiB": R["peak_rss_bytes"] // 2**20}, indent=1))
    sys.exit(0 if R["all_checks_pass"] else 1)


if __name__ == "__main__":
    main()

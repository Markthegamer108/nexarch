#!/usr/bin/env python3
"""G2 pilot side: exact grouping of every acquired pilot position.

usage: g2_build.py WIR_RAW N5K_RAW WORK_DIR [SAMPLE_N] [SEED]

1. Stream both raw pilot files (records after the converter's filter=1) in 4M-record chunks, compute the
   canonical words and the 128-bit index key, and append (h1, h2, src, idx) to 256 bucket files by the top
   8 bits of h1. Identical positions have identical h1, so they always share a bucket.
2. Per bucket (~0.5M entries): re-read each entry's record from the raw file, recompute its canonical words
   and check them against the stored key, sort by (h1, h2, canonical words, src, idx) and cut a new group
   wherever the canonical words change. One group = one distinct position; a 128-bit collision would show
   up as two groups under one key and is counted, never merged. The groups are counted a second time with
   no hash at all (sort by the canonical words only); the two counts must agree.
3. Representative of a group = its first entry by (src, idx): a position present in both sources is
   attributed to wrongIsRight (src 0), and within a source the earliest occurrence is kept.
4. Write the group table U (one row per distinct position, globally sorted by key) as raw arrays.
5. Mark the 8,533 UHO 8-move match-book positions, and draw the fixed sample S used by the hash-free
   cross-check in g2_corpus.py.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mb-audit"))
import numpy as np  # noqa: E402

import mb_fen  # noqa: E402
from g2_common import ENTRY, RECORD, SOURCES, U64, Monitor, canonical, expand_ranges, keys128, sha256  # noqa: E402

CHUNK = 4_000_000
NB = 256
U_FIELDS = [("h1", "<u8"), ("h2", "<u8"), ("w0", "<u8"), ("w1", "<u8"), ("w2", "<u8"), ("stm", "u1"),
            ("rep_src", "u1"), ("rep_idx", "<u4"), ("a", "<u4"), ("b", "<u4")]
BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "openings", "uho-8mvs.epd")


def lookup(U, G, h1, h2, w0, w1, w2, st):
    """Exact lookup: U row of each position, or -1. Key finds candidates, canonical words confirm them."""
    res = np.full(len(h1), -1, np.int64)
    left = np.searchsorted(U["h1"], h1, "left")
    c = np.flatnonzero(left < G)
    c = c[U["h1"][left[c]] == h1[c]]
    if len(c) == 0:
        return res
    right = np.searchsorted(U["h1"], h1[c], "right")
    cand, pos, _ = expand_ranges(left[c], right)
    rc = c[cand]
    eq = ((U["h2"][pos] == h2[rc]) & (U["w0"][pos] == w0[rc]) & (U["w1"][pos] == w1[rc])
          & (U["w2"][pos] == w2[rc]) & (U["stm"][pos] == st[rc]))
    res[rc[eq]] = pos[eq]
    return res


def main():
    wir, n5k, work = sys.argv[1], sys.argv[2], sys.argv[3]
    sample_n = int(sys.argv[4]) if len(sys.argv) > 4 else 200_000
    seed = int(sys.argv[5]) if len(sys.argv) > 5 else 20261129
    t0 = time.time()
    mon = Monitor()
    paths = {0: wir, 1: n5k}
    raw, info = {}, {"inputs": {}, "seconds": {}, "parameters": {"chunk": CHUNK, "buckets": NB,
                                                                 "sample_n": sample_n, "seed": seed}}
    for s, p in paths.items():
        size = os.path.getsize(p)
        assert size % 32 == 0, p
        raw[s] = np.memmap(p, dtype=RECORD, mode="r")
        info["inputs"][SOURCES[s]] = {"path": p, "bytes": size, "records": size // 32, "sha256": sha256(p)}
    total = sum(len(m) for m in raw.values())

    # 1. bucket by the top 8 bits of h1
    t = time.time()
    bdir = os.path.join(work, "buckets")
    os.makedirs(bdir, exist_ok=True)
    files = [open(os.path.join(bdir, f"b{b:03d}.bin"), "wb") for b in range(NB)]
    scan = {}
    for s, mm in raw.items():
        n, dirty, bad, stm_other = len(mm), 0, 0, 0
        for lo in range(0, n, CHUNK):
            rec = np.array(mm[lo:lo + CHUNK])
            w0, w1, w2, st, d, bd = canonical(rec)
            dirty += int(d.sum())
            bad += int(bd.sum())
            stm_other += int((st > 1).sum())
            h1, h2 = keys128(w0, w1, w2, st)
            e = np.empty(len(rec), ENTRY)
            e["h1"], e["h2"], e["src"] = h1, h2, s
            e["idx"] = np.arange(lo, lo + len(rec), dtype=np.uint32)
            b = (h1 >> U64(56)).astype(np.intp)
            order = np.argsort(b, kind="stable")
            e = e[order]
            cnt = np.bincount(b, minlength=NB)
            off = np.concatenate([[0], np.cumsum(cnt)])
            for k in np.flatnonzero(cnt):
                files[k].write(e[off[k]:off[k + 1]].tobytes())
        scan[SOURCES[s]] = {"records": n, "padding_not_zero": dirty, "over_32_pieces": bad, "stm_not_0_or_1": stm_other}
    for f in files:
        f.close()
    info["scan"] = scan
    info["seconds"]["bucket"] = round(time.time() - t, 1)

    # 2-4. exact groups per bucket -> U
    t = time.time()
    udir = os.path.join(work, "U")
    os.makedirs(udir, exist_ok=True)
    U = {nm: np.memmap(os.path.join(udir, f"{nm}.bin"), dtype=dt, mode="w+", shape=(total,)) for nm, dt in U_FIELDS}
    agg = {k: 0 for k in ("entries", "groups", "key_groups", "hash_free_groups", "key_collisions", "key_mismatch",
                          "groups_wir", "groups_n5k_only", "groups_in_both", "wir_within_source_duplicates",
                          "n5k_within_source_duplicates", "n5k_records_attributed_to_wir")}
    sizes, G, last_h1 = [], 0, None
    for b in range(NB):
        e = np.fromfile(os.path.join(bdir, f"b{b:03d}.bin"), dtype=ENTRY)
        n = len(e)
        sizes.append(n)
        if n == 0:
            continue
        w0, w1, w2 = np.empty(n, U64), np.empty(n, U64), np.empty(n, U64)
        st = np.empty(n, np.uint8)
        for s in (0, 1):
            pos = np.flatnonzero(e["src"] == s)
            if len(pos) == 0:
                continue
            idx = e["idx"][pos]
            o = np.argsort(idx, kind="stable")
            c0, c1, c2, cs, _, _ = canonical(raw[s][idx[o]])
            w0[pos[o]], w1[pos[o]], w2[pos[o]], st[pos[o]] = c0, c1, c2, cs
        g1, g2 = keys128(w0, w1, w2, st)
        agg["key_mismatch"] += int(((g1 != e["h1"]) | (g2 != e["h2"])).sum())
        h1, h2, src, idx = e["h1"], e["h2"], e["src"], e["idx"]
        o = np.lexsort((idx, src, st, w2, w1, w0, h2, h1))
        h1, h2, w0, w1, w2, st, src, idx = h1[o], h2[o], w0[o], w1[o], w2[o], st[o], src[o], idx[o]
        newkey = np.ones(n, bool)
        newkey[1:] = (h1[1:] != h1[:-1]) | (h2[1:] != h2[:-1])
        newpos = newkey.copy()
        newpos[1:] |= (w0[1:] != w0[:-1]) | (w1[1:] != w1[:-1]) | (w2[1:] != w2[:-1]) | (st[1:] != st[:-1])
        starts = np.flatnonzero(newpos)
        g = len(starts)
        o2 = np.lexsort((st, w2, w1, w0))  # hash-free recount
        x0, x1, x2, x3 = w0[o2], w1[o2], w2[o2], st[o2]
        hash_free = 1 + int(((x0[1:] != x0[:-1]) | (x1[1:] != x1[:-1]) | (x2[1:] != x2[:-1]) | (x3[1:] != x3[:-1])).sum())
        a = np.add.reduceat((src == 0).astype(np.int64), starts)
        bb = np.diff(np.append(starts, n)) - a
        sl = slice(G, G + g)
        U["h1"][sl], U["h2"][sl] = h1[starts], h2[starts]
        U["w0"][sl], U["w1"][sl], U["w2"][sl], U["stm"][sl] = w0[starts], w1[starts], w2[starts], st[starts]
        U["rep_src"][sl], U["rep_idx"][sl], U["a"][sl], U["b"][sl] = src[starts], idx[starts], a, bb
        if last_h1 is not None and h1[starts[0]] < last_h1:
            raise SystemExit(f"bucket {b} breaks the global key order")
        last_h1 = h1[starts[-1]]
        G += g
        agg["entries"] += n
        agg["groups"] += g
        agg["key_groups"] += int(newkey.sum())
        agg["hash_free_groups"] += hash_free
        agg["groups_wir"] += int((a > 0).sum())
        agg["groups_n5k_only"] += int(((a == 0) & (bb > 0)).sum())
        agg["groups_in_both"] += int(((a > 0) & (bb > 0)).sum())
        agg["wir_within_source_duplicates"] += int((a[a > 0] - 1).sum())
        agg["n5k_within_source_duplicates"] += int((bb[a == 0] - 1).sum())
        agg["n5k_records_attributed_to_wir"] += int(bb[a > 0].sum())
    agg["key_collisions"] = agg["groups"] - agg["key_groups"]
    for arr in U.values():
        arr.flush()
    del U
    for nm, dt in U_FIELDS:
        os.truncate(os.path.join(udir, f"{nm}.bin"), G * np.dtype(dt).itemsize)
    info["groups"] = agg
    info["bucket_entries"] = {"min": int(min(sizes)), "max": int(max(sizes)), "mean": round(float(np.mean(sizes)), 1)}
    info["seconds"]["group"] = round(time.time() - t, 1)
    ok = (agg["groups"] == agg["hash_free_groups"]) and agg["key_mismatch"] == 0 and agg["entries"] == total
    info["checks"] = {"hash_free_count_equals_group_count": agg["groups"] == agg["hash_free_groups"],
                      "stored_keys_recomputed_equal": agg["key_mismatch"] == 0,
                      "entries_equal_input_records": agg["entries"] == total,
                      "wir_identity": agg["groups_wir"] + agg["wir_within_source_duplicates"] == len(raw[0]),
                      "n5k_identity": (agg["groups_n5k_only"] + agg["n5k_within_source_duplicates"]
                                       + agg["n5k_records_attributed_to_wir"]) == len(raw[1])}
    with open(os.path.join(udir, "meta.json"), "w") as f:
        json.dump({"groups": G, "fields": U_FIELDS}, f)

    # 5. UHO book and the hash-free verification sample
    t = time.time()
    U = {nm: np.memmap(os.path.join(udir, f"{nm}.bin"), dtype=dt, mode="r", shape=(G,)) for nm, dt in U_FIELDS}
    book = []
    for line in open(BOOK):
        fen = line.split(";")[0].split("|")[0].strip()
        if fen and not fen.startswith("#"):
            book.append(mb_fen.record(fen))
    book = np.concatenate(book)
    bw = canonical(book)
    bpos = lookup(U, G, *keys128(*bw[:4]), *bw[:4])
    uho = np.unique(bpos[bpos >= 0])
    np.save(os.path.join(work, "uho_rows.npy"), uho)
    info["uho_book"] = {"positions": int(len(book)), "rows_matched": int(len(uho)),
                        "by_source": {SOURCES[s]: int((np.asarray(U["rep_src"][uho]) == s).sum()) for s in (0, 1)}}
    rng = np.random.default_rng(seed)
    gi = np.sort(rng.choice(total, sample_n, replace=False))  # uniform over all acquired records
    n0 = len(raw[0])
    m1 = gi >= n0
    s_src = np.concatenate([np.zeros(int((~m1).sum()), np.uint8), np.ones(int(m1.sum()), np.uint8)])
    s_idx = np.concatenate([gi[~m1], gi[m1] - n0]).astype(np.uint32)
    parts = [canonical(raw[0][s_idx[s_src == 0]]), canonical(raw[1][s_idx[s_src == 1]])]
    sw0, sw1, sw2, sst = (np.concatenate([parts[0][i], parts[1][i]]) for i in range(4))
    srow = lookup(U, G, *keys128(sw0, sw1, sw2, sst), sw0, sw1, sw2, sst)
    if (srow < 0).any():
        raise SystemExit(f"{int((srow < 0).sum())} sample positions have no group row")
    o = np.lexsort((sst, sw2, sw1, sw0))
    np.savez(os.path.join(work, "sample.npz"), w0=sw0[o], w1=sw1[o], w2=sw2[o], stm=sst[o],
             src=s_src[o], idx=s_idx[o], row=srow[o])
    info["sample"] = {"n": int(sample_n), "seed": seed, "from_wir": int((s_src == 0).sum()),
                      "from_n5k": int((s_src == 1).sum()), "distinct_rows": int(len(np.unique(srow)))}
    info["seconds"]["book_and_sample"] = round(time.time() - t, 1)
    t = time.time()
    info["U_sha256"] = {nm: sha256(os.path.join(udir, f"{nm}.bin")) for nm, _ in U_FIELDS}
    info["seconds"]["hash_outputs"] = round(time.time() - t, 1)
    info["seconds"]["total"] = round(time.time() - t0, 1)
    info["memory"] = mon.stop()
    info["throughput_records_per_s"] = round(total / max(1e-9, info["seconds"]["bucket"] + info["seconds"]["group"]))
    with open(os.path.join(work, "build.json"), "w") as f:
        json.dump(info, f, indent=1)
    print(json.dumps(info, indent=1))
    if not ok or not all(info["checks"].values()):
        raise SystemExit("G2 build checks failed")


if __name__ == "__main__":
    main()

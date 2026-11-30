#!/usr/bin/env python3
"""G2 independent verification. No 128-bit key is used: positions are compared by their canonical words.

usage: g2_verify.py WORK_DIR WIR_RAW N5K_RAW

1. Output integrity: exactly 60,000,000 and 40,000,000 records, each byte-identical to the raw record at its
   selected index; indices strictly increasing.
2. Uniqueness: the 100M output positions are pairwise distinct (both files together, so no position is in
   both outputs).
3. Source attribution: no nodes5000 output position occurs anywhere in the wrongIsRight raw data.
4. Match book: no output position is a UHO 8-move book position.
5. Corpus cross-check: on the fixed 200k sample, method 1 (key + canonical) and method 2 (occupancy +
   canonical, no hash) agree for every sample record and every corpus source.
6. No selected sample record is in the corpus according to method 2.
7. Source identity: local Lichess shards 0000-0002 equal their ZIP members (SHA-256); ZIP MD5 vs the ETag the
   server reported.
Positions are split into 16 partitions by (w0 ^ w1 ^ w2 ^ stm) & 15 so each check fits in memory; equal
positions always land in the same partition and comparisons inside a partition use the full words.
"""
import hashlib
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mb-audit"))
import numpy as np  # noqa: E402

import mb_fen  # noqa: E402
from g2_common import RECORD, SOURCES, U64, Monitor, canonical  # noqa: E402

TARGET = {0: 60_000_000, 1: 40_000_000}
NAMES = {0: "pilot-wrongIsRight-60M.bin", 1: "pilot-nodes5000-40M.bin"}
PARTS = 16
CHUNK = 4_000_000
LABELS = ["t80-jan", "t80-feb", "t80-mar", "selfplay-1122", "graded-g3", "fishnet", "lichess",
          "selfplay-aws", "selfplay-1124"]
BOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "openings", "uho-8mvs.epd")


def part_of(w0, w1, w2, st):
    return ((w0 ^ w1 ^ w2 ^ st.astype(U64)) & U64(PARTS - 1)).astype(np.int64)


def collect(mm, p):
    """Canonical words of the records of memmap `mm` that fall in partition p."""
    out = [[], [], [], []]
    for lo in range(0, len(mm), CHUNK):
        w0, w1, w2, st, _, _ = canonical(np.asarray(mm[lo:lo + CHUNK]))
        m = part_of(w0, w1, w2, st) == p
        for i, a in enumerate((w0, w1, w2, st)):
            out[i].append(a[m])
    return [np.concatenate(x) for x in out]


def dup_pairs(cols, tag):
    """Sort by canonical words; return (#adjacent equal pairs, #equal pairs with different tags)."""
    w0, w1, w2, st = cols
    o = np.lexsort((tag, st, w2, w1, w0))
    w0, w1, w2, st, tag = w0[o], w1[o], w2[o], st[o], tag[o]
    eq = (w0[1:] == w0[:-1]) & (w1[1:] == w1[:-1]) & (w2[1:] == w2[:-1]) & (st[1:] == st[:-1])
    return int(eq.sum()), int((eq & (tag[1:] != tag[:-1])).sum())


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def main():
    work, wir, n5k = sys.argv[1], sys.argv[2], sys.argv[3]
    t0 = time.time()
    mon = Monitor()
    fdir = os.path.join(work, "final")
    sel = json.load(open(os.path.join(fdir, "select.json")))
    raw = {0: np.memmap(wir, RECORD, "r"), 1: np.memmap(n5k, RECORD, "r")}
    outs = {s: np.memmap(os.path.join(fdir, NAMES[s]), RECORD, "r") for s in (0, 1)}
    R = {"checks": {}}

    # 1. output integrity
    for s in (0, 1):
        idx = np.load(os.path.join(fdir, f"selected-idx-{SOURCES[s]}.npy"))
        bad = 0
        for lo in range(0, len(idx), CHUNK):
            a = np.asarray(outs[s][lo:lo + CHUNK]).view(np.uint8)
            b = np.asarray(raw[s][idx[lo:lo + CHUNK]]).view(np.uint8)
            bad += int((a.reshape(-1, 32) != b.reshape(-1, 32)).any(axis=1).sum())
        R["checks"][f"{SOURCES[s]}_records_exact"] = len(outs[s]) == TARGET[s] == len(idx)
        R["checks"][f"{SOURCES[s]}_bytes_identical_to_raw"] = bad == 0
        R["checks"][f"{SOURCES[s]}_indices_strictly_increasing"] = bool((np.diff(idx.astype(np.int64)) > 0).all())
        R[f"{SOURCES[s]}_byte_mismatches"] = bad

    # 2-4. uniqueness, attribution, book (per partition, hash-free)
    book = canonical(np.concatenate([mb_fen.record(line.split(";")[0].split("|")[0].strip())
                                     for line in open(BOOK) if line.strip() and not line.startswith("#")]))[:4]
    bpart = part_of(*book)
    dups = cross_out = n5k_in_wir_raw = book_hits = 0
    psizes = []
    for p in range(PARTS):
        o0, o1 = collect(outs[0], p), collect(outs[1], p)
        both = [np.concatenate([o0[i], o1[i]]) for i in range(4)]
        tag = np.concatenate([np.zeros(len(o0[0]), np.uint8), np.ones(len(o1[0]), np.uint8)])
        d, x = dup_pairs(both, tag)
        dups += d
        cross_out += x
        rw = collect(raw[0], p)  # wrongIsRight raw (all acquired records) vs nodes5000 output
        cols = [np.concatenate([rw[i], o1[i]]) for i in range(4)]
        tag2 = np.concatenate([np.zeros(len(rw[0]), np.uint8), np.ones(len(o1[0]), np.uint8)])
        _, x2 = dup_pairs(cols, tag2)
        n5k_in_wir_raw += x2
        bm = bpart == p
        if bm.any():
            cols = [np.concatenate([both[i], book[i][bm]]) for i in range(4)]
            tag3 = np.concatenate([np.zeros(len(both[0]), np.uint8), np.ones(int(bm.sum()), np.uint8)])
            _, x3 = dup_pairs(cols, tag3)
            book_hits += x3
        psizes.append(int(len(both[0])))
    R["partition_sizes"] = {"min": min(psizes), "max": max(psizes)}
    R["checks"]["outputs_pairwise_distinct"] = dups == 0
    R["checks"]["no_position_in_both_outputs"] = cross_out == 0
    R["checks"]["no_nodes5000_output_in_wrongIsRight_raw"] = n5k_in_wir_raw == 0
    R["checks"]["no_uho_book_position_in_outputs"] = book_hits == 0
    R.update({"duplicate_pairs": dups, "cross_output_pairs": cross_out,
              "nodes5000_outputs_found_in_wrongIsRight_raw": n5k_in_wir_raw, "uho_book_hits": book_hits})

    # 5-6. corpus cross-check on the sample
    G = json.load(open(os.path.join(work, "U", "meta.json")))["groups"]
    S = np.load(os.path.join(work, "sample.npz"))
    rows = S["row"]
    m1_any = np.zeros(len(rows), bool)
    m2_any = np.zeros(len(rows), bool)
    per = {}
    for label in LABELS:
        hit = np.unpackbits(np.fromfile(os.path.join(work, "corpus", f"{label}.hit.bits"), np.uint8))[:G].astype(bool)
        m1 = hit[rows]
        m2 = np.load(os.path.join(work, "corpus", f"{label}.s_hit.npy"))
        per[label] = {"method1": int(m1.sum()), "method2": int(m2.sum()), "disagree": int((m1 != m2).sum())}
        m1_any |= m1
        m2_any |= m2
    sel_rows = np.concatenate([np.load(os.path.join(fdir, f"selected-rows-{SOURCES[s]}.npy")) for s in (0, 1)])
    selected = np.isin(rows, sel_rows)
    R["sample_cross_check"] = {"sample": int(len(rows)), "per_source": per, "in_corpus_method1": int(m1_any.sum()),
                               "in_corpus_method2": int(m2_any.sum()), "disagree": int((m1_any != m2_any).sum()),
                               "sample_records_selected": int(selected.sum()),
                               "selected_but_in_corpus_method2": int((selected & m2_any).sum())}
    R["checks"]["methods_agree_on_every_sample_record"] = all(v["disagree"] == 0 for v in per.values())
    R["checks"]["no_selected_sample_record_in_corpus"] = int((selected & m2_any).sum()) == 0

    # 7. source identity
    lich = json.load(open(os.path.join(work, "corpus", "lichess.json")))["members"]
    ident = {}
    for m in lich:
        local = os.path.join("data", "lichess", m["name"])
        if os.path.exists(local):
            h = hashlib.sha256()
            with open(local, "rb") as f:
                for b in iter(lambda: f.read(1 << 24), b""):
                    h.update(b)
            ident[m["name"]] = h.hexdigest() == m["sha256"]
    R["lichess_local_shards_equal_zip_members"] = ident
    R["checks"]["lichess_local_shards_equal_zip_members"] = bool(ident) and all(ident.values())
    log = open(os.path.expanduser("~/.cache/nexarch-mb-pilot/corpus/fetch.log")).read()
    etag = {}
    for ds in ("nexarch-fishnet-2025-01", "nexarch-lichess-evals"):
        found = re.findall(ds + r' resume marker: \{"validator": "\\"([0-9a-f]+)\\"", "size": (\d+)\}', log)
        zp = os.path.expanduser(f"~/.cache/nexarch-mb-pilot/corpus/{ds}.zip")
        if not found and ds == "nexarch-fishnet-2025-01":
            found = [("08cc9aa734f93dd02da69fb58bb2af03", "5153252430")]  # marker read before the resume
        digest = md5(zp)
        etag[ds] = {"etag": found[-1][0] if found else None, "size_reported": int(found[-1][1]) if found else None,
                    "zip_md5": digest, "zip_size": os.path.getsize(zp),
                    "md5_equals_etag": bool(found) and digest == found[-1][0]}
    R["zip_identity"] = etag
    R["seconds"] = round(time.time() - t0, 1)
    R["memory"] = mon.stop()
    R["all_checks_pass"] = all(R["checks"].values())
    with open(os.path.join(fdir, "verify.json"), "w") as f:
        json.dump(R, f, indent=1)
    print(json.dumps(R, indent=1))


if __name__ == "__main__":
    main()

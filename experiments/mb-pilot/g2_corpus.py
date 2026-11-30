#!/usr/bin/env python3
"""G2 corpus side: which distinct pilot positions occur in one corpus source.

usage: g2_corpus.py --u WORK/U --sample WORK/sample.npz --label NAME --expect N --out PREFIX
                    (--stdin | --files F [F ...] | --zip Z)

Method 1 (every pilot position): each corpus record's 128-bit key is looked up in the pilot group table U and
every candidate is confirmed by comparing the canonical words. A record whose key matches but whose canonical
words differ is counted as a collision and is never treated as a duplicate.

Method 2 (independent check, no hash): for the fixed sample S of pilot records, corpus records with the same
occupancy word are found by binary search, then the remaining canonical words are compared. Per sample record
the two methods must agree (checked in g2_verify.py).

Input is read in 4M-record chunks. ZIP members are streamed without extraction; zipfile verifies each member's
CRC-32 at its end, and the member's SHA-256 is recorded. Writes PREFIX.hit.bits (method-1 rows found, packed),
PREFIX.s_hit.npy (method-2 sample hits) and PREFIX.json.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from g2_common import RECORD, Monitor, canonical, expand_ranges, keys128  # noqa: E402

CHUNK = 4_000_000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--u", required=True)
    ap.add_argument("--sample", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--expect", type=int, required=True)
    ap.add_argument("--out", required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--stdin", action="store_true")
    g.add_argument("--files", nargs="+")
    g.add_argument("--zip")
    a = ap.parse_args()
    t0 = time.time()
    mon = Monitor()
    meta = json.load(open(os.path.join(a.u, "meta.json")))
    G = meta["groups"]
    dt = dict((k, v) for k, v in meta["fields"])
    U = {k: np.memmap(os.path.join(a.u, f"{k}.bin"), dtype=dt[k], mode="r", shape=(G,))
         for k in ("h1", "h2", "w0", "w1", "w2", "stm")}
    S = np.load(a.sample)
    sw0, sw1, sw2, sst = S["w0"], S["w1"], S["w2"], S["stm"]
    hit = np.zeros(G, bool)
    s_hit = np.zeros(len(sw0), bool)
    st = {k: 0 for k in ("records", "padding_not_zero", "over_32_pieces", "stm_not_0_or_1", "h1_candidates",
                         "key_matches", "matched_records", "collision_records", "m2_occupancy_candidates",
                         "m2_matched_pairs")}

    def process(buf):
        rec = np.frombuffer(buf, dtype=RECORD)
        w0, w1, w2, s, dirty, bad = canonical(rec)
        st["records"] += len(rec)
        st["padding_not_zero"] += int(dirty.sum())
        st["over_32_pieces"] += int(bad.sum())
        st["stm_not_0_or_1"] += int((s > 1).sum())
        h1, h2 = keys128(w0, w1, w2, s)
        left = np.searchsorted(U["h1"], h1, "left")
        c = np.flatnonzero(left < G)
        c = c[U["h1"][left[c]] == h1[c]]
        if len(c):
            right = np.searchsorted(U["h1"], h1[c], "right")
            cand, pos, starts = expand_ranges(left[c], right)
            rc = c[cand]
            keq = U["h2"][pos] == h2[rc]
            ceq = keq & (U["w0"][pos] == w0[rc]) & (U["w1"][pos] == w1[rc]) & (U["w2"][pos] == w2[rc]) & (U["stm"][pos] == s[rc])
            any_k = np.logical_or.reduceat(keq, starts)
            any_c = np.logical_or.reduceat(ceq, starts)
            st["h1_candidates"] += len(c)
            st["key_matches"] += int(any_k.sum())
            st["matched_records"] += int(any_c.sum())
            st["collision_records"] += int((any_k & ~any_c).sum())
            hit[pos[ceq]] = True
        l2 = np.searchsorted(sw0, w0, "left")
        r2 = np.searchsorted(sw0, w0, "right")
        c2 = np.flatnonzero(r2 > l2)
        if len(c2):
            cand2, pos2, _ = expand_ranges(l2[c2], r2[c2])
            rc2 = c2[cand2]
            eq2 = (sw1[pos2] == w1[rc2]) & (sw2[pos2] == w2[rc2]) & (sst[pos2] == s[rc2])
            s_hit[pos2[eq2]] = True
            st["m2_occupancy_candidates"] += len(c2)
            st["m2_matched_pairs"] += int(eq2.sum())

    def run(name, f, size=None, crc=None):
        h = hashlib.sha256()
        pend, n0, t = b"", st["records"], time.time()
        while True:
            data = f.read(CHUNK * 32)
            if not data:
                break
            h.update(data)
            if pend:
                data, pend = pend + data, b""
            r = len(data) % 32
            if r:
                data, pend = data[:-r], data[-r:]
            if data:
                process(data)
        if pend:
            raise SystemExit(f"{name}: stream ended inside a record ({len(pend)} bytes)")
        n = st["records"] - n0
        return {"name": name, "records": n, "bytes": n * 32, "sha256": h.hexdigest(), "zip_size": size,
                "zip_crc32": None if crc is None else f"{crc:08x}", "crc_verified": crc is not None,
                "seconds": round(time.time() - t, 1)}

    members = []
    if a.stdin:
        members.append(run("stdin", sys.stdin.buffer))
    elif a.files:
        for p in a.files:
            with open(p, "rb") as f:
                members.append(run(p, f))
    else:
        with zipfile.ZipFile(a.zip) as zf:
            infos = sorted((i for i in zf.infolist() if i.filename.endswith(".bin")), key=lambda i: i.filename)
            for info in infos:
                with zf.open(info) as f:  # zipfile raises BadZipFile here if the CRC-32 does not match
                    m = run(info.filename, f, info.file_size, info.CRC)
                m["size_matches_zip_entry"] = m["bytes"] == info.file_size
                members.append(m)
    np.packbits(hit).tofile(a.out + ".hit.bits")
    np.save(a.out + ".s_hit.npy", s_hit)
    secs = time.time() - t0
    summary = {"label": a.label, "expect": a.expect, "count_ok": st["records"] == a.expect,
               "stats": st, "rows_hit": int(hit.sum()), "sample_hits": int(s_hit.sum()), "members": members,
               "seconds": round(secs, 1), "records_per_s": round(st["records"] / max(secs, 1e-9)),
               "memory": mon.stop(), "groups": G}
    with open(a.out + ".json", "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps({k: summary[k] for k in ("label", "count_ok", "rows_hit", "sample_hits", "seconds")}), flush=True)
    if not summary["count_ok"]:
        raise SystemExit(f"{a.label}: {st['records']:,} records, expected {a.expect:,}")


if __name__ == "__main__":
    main()

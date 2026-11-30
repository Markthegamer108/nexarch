#!/usr/bin/env python3
"""G2 selection: drop corpus duplicates and match-book positions, then take the approved 60M + 40M.

usage: g2_select.py WORK_DIR WIR_RAW N5K_RAW

A group (one distinct position, see g2_build.py) is dropped if any corpus source contains it (method 1 of
g2_corpus.py: key lookup confirmed by the canonical words) or if it is a UHO 8-move match-book position.
Survivors are selected per source by hash priority: U is sorted by the 128-bit key, so the first N surviving
rows of a source in table order are a uniform, deterministic, order-independent sample. A position in both
sources belongs to wrongIsRight. If a source has fewer survivors than its approved count, nothing is written
and the shortfall is reported: the 60/40 split is never changed silently.

Outputs in WORK/final: pilot-wrongIsRight-60M.bin and pilot-nodes5000-40M.bin (raw records, raw-file order,
scores not yet calibrated), the selected raw indices and rows, and select.json.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np  # noqa: E402

from g2_common import RECORD, SOURCES, Monitor, sha256  # noqa: E402

CORPUS_SOURCES = {"t80-jan": 236_453_680, "t80-feb": 425_309_969, "t80-mar": 538_931_679,
                  "selfplay-1122": 83_101_759, "graded-g3": 33_516_621, "fishnet": 435_613_130,
                  "lichess": 289_759_105}
EXTRA_SOURCES = {"selfplay-aws": 1_189_526, "selfplay-1124": 605_640}  # attached by the h1024 launcher too
CORPUS = sum(CORPUS_SOURCES.values())  # 2,042,685,943
TARGET = {0: 60_000_000, 1: 40_000_000}
NAMES = {0: "pilot-wrongIsRight-60M.bin", 1: "pilot-nodes5000-40M.bin"}
CHUNK = 4_000_000


def main():
    work, wir, n5k = sys.argv[1], sys.argv[2], sys.argv[3]
    t0 = time.time()
    mon = Monitor()
    assert CORPUS == 2_042_685_943
    meta = json.load(open(os.path.join(work, "U", "meta.json")))
    G = meta["groups"]
    build = json.load(open(os.path.join(work, "build.json")))
    rep_src = np.fromfile(os.path.join(work, "U", "rep_src.bin"), np.uint8)
    rep_idx = np.memmap(os.path.join(work, "U", "rep_idx.bin"), np.uint32, "r", shape=(G,))
    assert len(rep_src) == G
    in_corpus = np.zeros(G, bool)
    in_extra = np.zeros(G, bool)
    sources = {}
    for label, expect in {**CORPUS_SOURCES, **EXTRA_SOURCES}.items():
        j = json.load(open(os.path.join(work, "corpus", f"{label}.json")))
        if not j["count_ok"] or j["stats"]["records"] != expect:
            raise SystemExit(f"{label}: record count {j['stats']['records']:,} != {expect:,}")
        hit = np.unpackbits(np.fromfile(os.path.join(work, "corpus", f"{label}.hit.bits"), np.uint8))[:G].astype(bool)
        (in_corpus if label in CORPUS_SOURCES else in_extra)[...] |= hit
        sources[label] = {"records": j["stats"]["records"], "rows_hit": int(hit.sum()),
                          "rows_hit_by_pilot_source": {SOURCES[s]: int((hit & (rep_src == s)).sum()) for s in (0, 1)},
                          "matched_records": j["stats"]["matched_records"],
                          "collision_records": j["stats"]["collision_records"],
                          "padding_not_zero": j["stats"]["padding_not_zero"]}
    uho = np.zeros(G, bool)
    uho[np.load(os.path.join(work, "uho_rows.npy"))] = True
    drop = in_corpus | in_extra | uho
    stages = {}
    for s in (0, 1):
        m = rep_src == s
        stages[SOURCES[s]] = {"distinct_positions": int(m.sum()),
                              "in_corpus": int((m & in_corpus).sum()),
                              "in_h1024_extra_selfplay_only": int((m & in_extra & ~in_corpus).sum()),
                              "uho_book_only": int((m & uho & ~in_corpus & ~in_extra).sum()),
                              "unique_new": int((m & ~drop).sum())}
    shortfall = {SOURCES[s]: TARGET[s] - stages[SOURCES[s]]["unique_new"] for s in (0, 1)
                 if stages[SOURCES[s]]["unique_new"] < TARGET[s]}
    out = {"targets": {SOURCES[s]: TARGET[s] for s in (0, 1)}, "stages": stages, "corpus_sources": sources,
           "corpus_records": CORPUS, "build_groups": build["groups"], "shortfall": shortfall}
    fdir = os.path.join(work, "final")
    os.makedirs(fdir, exist_ok=True)
    if shortfall:
        out["written"] = False
        with open(os.path.join(fdir, "select.json"), "w") as f:
            json.dump(out, f, indent=1)
        print(json.dumps(out, indent=1))
        raise SystemExit(f"shortfall, nothing written: {shortfall}")
    raw = {0: np.memmap(wir, RECORD, "r"), 1: np.memmap(n5k, RECORD, "r")}
    outputs = {}
    for s in (0, 1):
        rows = np.flatnonzero((rep_src == s) & ~drop)[:TARGET[s]]  # hash priority: table (key) order
        np.save(os.path.join(fdir, f"selected-rows-{SOURCES[s]}.npy"), rows)
        idx = np.sort(np.asarray(rep_idx[rows]))
        np.save(os.path.join(fdir, f"selected-idx-{SOURCES[s]}.npy"), idx)
        path = os.path.join(fdir, NAMES[s])
        with open(path, "wb") as f:
            for lo in range(0, len(idx), CHUNK):
                f.write(np.asarray(raw[s][idx[lo:lo + CHUNK]]).tobytes())
        outputs[SOURCES[s]] = {"file": path, "records": int(len(idx)), "bytes": os.path.getsize(path),
                               "sha256": sha256(path), "max_selected_key_row": int(rows[-1])}
    pilot = sum(TARGET.values())
    extras = sum(EXTRA_SOURCES.values())
    out.update({"written": True, "outputs": outputs,
                "split": {SOURCES[s]: round(TARGET[s] / pilot, 4) for s in (0, 1)},
                "mixture": {"corpus": CORPUS, "pilot": pilot, "total": CORPUS + pilot,
                            "pilot_share": round(pilot / (CORPUS + pilot), 6),
                            "with_h1024_extra_selfplay": {"total": CORPUS + extras + pilot,
                                                          "pilot_share": round(pilot / (CORPUS + extras + pilot), 6)}},
                "seconds": round(time.time() - t0, 1), "memory": mon.stop()})
    with open(os.path.join(fdir, "select.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

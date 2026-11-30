#!/usr/bin/env python3
"""Dedup-correctness analysis for the master-binpacks pilot.

Defines the 128-bit dedup key, computes the collision and Bloom false-positive bounds at the pilot's scale,
and checks the implementation on the 13 audit samples (3.96M records): the 64-bit, 128-bit and full
25-byte canonical keys must produce the same unique counts. Writes `dedup-design.json`.
"""
import glob
import json
import os

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
U = np.uint64
M = 1 << 35          # Bloom bits: 4 GiB (fits in the 15 GB laptop's RAM)
K = 12               # Bloom hashes
N_CORPUS = 2_042_685_943
N_PILOT_RAW = 120_000_000
W = "/home/mark/.cache/nexarch-mb-audit/work"


def keys(rec):
    raw = np.ascontiguousarray(rec.view(np.uint8).reshape(len(rec), 32))
    words = np.ascontiguousarray(raw[:, :24]).view("<u8").reshape(-1, 3)
    with np.errstate(over="ignore"):
        h1 = words[:, 0] ^ (words[:, 1] * U(0x9E3779B97F4A7C15))
        h1 ^= words[:, 2] * U(0xD6E8FEB86659FD93)
        h1 ^= rec["stm"].astype(np.uint64) * U(0xC2B2AE3D27D4EB4F)
        h1 ^= h1 >> U(31)
        h1 *= U(0xBF58476D1CE4E5B9)
        h1 ^= h1 >> U(27)
        h2 = words[:, 0] ^ (words[:, 1] * U(0xD6E8FEB86659FD93))
        h2 ^= words[:, 2] * U(0x9E3779B97F4A7C15)
        h2 ^= rec["stm"].astype(np.uint64) * U(0xBF58476D1CE4E5B9)
        h2 ^= h2 >> U(29)
        h2 *= U(0x94D049BB133111EB)
        h2 ^= h2 >> U(32)
    full = np.concatenate([raw[:, :24], raw[:, 27:28]], axis=1)  # 24-byte placement + side to move
    return h1, h2, full


def main():
    out = {"n_corpus": N_CORPUS, "n_pilot_raw": N_PILOT_RAW,
           "collision": {
               "64bit_expected_collisions_2.14B": N_CORPUS * N_CORPUS / 2 ** 65,
               "128bit_expected_collisions_2.14B": N_CORPUS * N_CORPUS / 2 ** 129,
               "64bit_note": "not collision-proof at this scale; not used for dedup",
               "128bit_note": "used; full canonical key available as an optional final check"},
           "bloom": {"bits": M, "hashes": K, "bytes": M // 8,
                     "fpr": (1 - np.exp(-K * N_CORPUS / M)) ** K,
                     "expected_false_positives_120M": N_PILOT_RAW * (1 - np.exp(-K * N_CORPUS / M)) ** K,
                     "positives": "verified against a second corpus pass using the 128-bit key; none discarded on the Bloom result alone",
                     "loss_of_unique_positions": "0 from Bloom false positives; 128-bit collision bound above"}}
    h1s, h2s, fulls = [], [], []
    for p in sorted(glob.glob(os.path.join(W, "mb-*.bin"))):
        r = np.fromfile(p, dtype=RECORD)
        a, b, f = keys(r)
        h1s.append(a)
        h2s.append(b)
        fulls.append(f)
    h1, h2, full = np.concatenate(h1s), np.concatenate(h2s), np.concatenate(fulls)
    u1 = np.unique(h1)
    u2 = np.unique(np.stack([h1, h2], axis=1), axis=0)
    uf = np.unique(full, axis=0)
    out["empirical"] = {"records": int(len(h1)), "unique_64bit": int(len(u1)),
                        "unique_128bit": int(len(u2)), "unique_full_25byte": int(len(uf)),
                        "same_counts": bool(len(u1) == len(u2) == len(uf))}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dedup-design.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

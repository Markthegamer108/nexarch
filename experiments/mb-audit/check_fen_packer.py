#!/usr/bin/env python3
"""Validate mb_fen.record() against records the converter wrote from the same positions.

usage: check_fen_packer.py FENS.txt RECORDS.bin

tools/binpack/binpack2nexarch.cpp writes `fens=FILE` for the first 5,000 kept records, in record order.
This checks that packing those FENs reproduces the stored occupancy, piece codes, side to move and score.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mb_fen import lround, record  # noqa: E402

RECORD = np.dtype([("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
                   ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1")])
fens, scores = [], []
for line in open(sys.argv[1]):
    fen, score, _ = [x.strip() for x in line.split("|")]
    fens.append(fen)
    scores.append(int(score))
rec = np.fromfile(sys.argv[2], dtype=RECORD, count=len(fens))
bad = {"occ": 0, "pcs": 0, "stm": 0, "score": 0, "fullmove": 0}
for i, (fen, score) in enumerate(zip(fens, scores)):
    r = record(fen)
    if int(r["occ"][0]) != int(rec["occ"][i]):
        bad["occ"] += 1
    if not np.array_equal(r["pcs"][0], rec["pcs"][i]):
        bad["pcs"] += 1
    if int(r["stm"][0]) != int(rec["stm"][i]):
        bad["stm"] += 1
    if lround(score * 100 / 208) != int(rec["score"][i]):
        bad["score"] += 1
    if int(r["fullmove"][0]) != int(rec["fullmove"][i]):
        bad["fullmove"] += 1
print(f"{len(fens)} FENs checked; mismatches {bad}")

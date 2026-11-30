#!/usr/bin/env python3
"""Pack FENs into the converter's 32-byte Nexarch record layout, for fingerprint comparisons.

The layout is that of tools/binpack/binpack2nexarch.cpp: occupancy bitboard (8 B), piece codes packed
two per byte in square order (colour*6 + type, type pawn 0 .. king 5; 16 B), score (i16, White's view),
result+1, side to move (0 = White), fullmove (u16), halfmove counter.

usage: mb_fen.py FENS.epd OUT.npy      # writes the sorted unique fingerprints of the positions
"""
import math
import sys

import chess
import numpy as np

TYPE = [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING]
CODE = {pt: i for i, pt in enumerate(TYPE)}
U = np.uint64


def lround(x):
    """C lround: round half away from zero (Python's round() is half to even)."""
    return int(math.floor(x + 0.5)) if x >= 0 else int(math.ceil(x - 0.5))


def record(fen):
    b = chess.Board(fen)
    occ = int(b.occupied)
    pcs = bytearray(16)
    k = 0
    for sq in chess.scan_forward(occ):
        p = b.piece_at(sq)
        code = (0 if p.color == chess.WHITE else 1) * 6 + CODE[p.piece_type]
        pcs[k // 2] |= code << ((k & 1) * 4)
        k += 1
    rec = np.zeros(1, dtype=[("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
                             ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1")])
    rec["occ"] = occ
    rec["pcs"][0] = np.frombuffer(bytes(pcs), np.uint8)
    rec["stm"] = 0 if b.turn == chess.WHITE else 1
    rec["fullmove"] = b.fullmove_number
    rec["halfmove"] = b.halfmove_clock
    return rec


def fingerprint(rec):
    """Same key as tools/audit_holdout.py: first 24 bytes (placement) + side to move."""
    words = np.ascontiguousarray(rec.view(np.uint8).reshape(len(rec), 32)[:, :24]).view("<u8").reshape(-1, 3)
    with np.errstate(over="ignore"):
        h = words[:, 0] ^ (words[:, 1] * U(0x9E3779B97F4A7C15))
        h ^= words[:, 2] * U(0xD6E8FEB86659FD93)
        h ^= rec["stm"].astype(np.uint64) * U(0xC2B2AE3D27D4EB4F)
        h ^= h >> U(31)
        h *= U(0xBF58476D1CE4E5B9)
        return h ^ (h >> U(27))


def main():
    out = sys.argv[2]
    fps = []
    n = 0
    with open(sys.argv[1]) as f:
        for line in f:
            fen = line.split(";")[0].split("|")[0].strip()
            if not fen or fen.startswith("#"):
                continue
            fps.append(fingerprint(record(fen)))
            n += 1
    u = np.unique(np.concatenate(fps)) if fps else np.array([], np.uint64)
    np.save(out, u)
    print(f"{n} FENs, {len(u)} unique fingerprints -> {out}")


if __name__ == "__main__":
    main()

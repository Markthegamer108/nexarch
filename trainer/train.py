#!/usr/bin/env python3
import argparse
import json
import concurrent.futures
import glob
import math
import os
import struct
import time

import numpy as np
import torch
import torch.nn as nn

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
assert RECORD.itemsize == 32
QA, QB, SCALE = 255, 64, 400
PAD = 768
THREAT_INPUTS = 648
THREAT_MAX = 128

# Pawn attacks table (used for threat features: pawn and knight attackers only).
PAWN_ATTACKS_TRAIN = np.zeros((2, 64), dtype=np.uint64)
for sq in range(64):
    f, r = sq & 7, sq >> 3
    # White pawns attack north-east (sq+9) and north-west (sq+7)
    if r < 7 and f < 7: PAWN_ATTACKS_TRAIN[0, sq] |= 1 << (sq + 9)
    if r < 7 and f > 0: PAWN_ATTACKS_TRAIN[0, sq] |= 1 << (sq + 7)
    # Black pawns attack south-east (sq-7) and south-west (sq-9)
    if r > 0 and f < 7: PAWN_ATTACKS_TRAIN[1, sq] |= 1 << (sq - 7)
    if r > 0 and f > 0: PAWN_ATTACKS_TRAIN[1, sq] |= 1 << (sq - 9)

KNIGHT_ATTACKS_TRAIN = np.zeros(64, dtype=np.uint64)
knight_deltas = [(-2, -1), (-2, 1), (-1, -2), (-1, 2), (1, -2), (1, 2), (2, -1), (2, 1)]
for sq in range(64):
    f, r = sq & 7, sq >> 3
    mask = 0
    for df, dr in knight_deltas:
        nf, nr = f + df, r + dr
        if 0 <= nf < 8 and 0 <= nr < 8:
            mask |= 1 << (nr * 8 + nf)
    KNIGHT_ATTACKS_TRAIN[sq] = mask
# Attacker-centric threat enumeration: for every (colour, pawn/knight, square) the attacked squares as a padded
# list, so a batch only touches the ~10 pawns/knights per position instead of scanning all rows for all 256
# (class, square) combinations. [colour][type][square][k] and the active count. ATTACK_MASK is the bitboard, used
# to discard attackers with no enemy on an attacked square before the expensive per-victim expansion.
ATTACK_SQ = np.zeros((2, 2, 64, 8), np.int16)
ATTACK_N = np.zeros((2, 2, 64), np.int8)
ATTACK_MASK = np.zeros((2, 2, 64), np.uint64)
for _color in (0, 1):
    for _atype in (0, 1):
        for _sq in range(64):
            _mask = PAWN_ATTACKS_TRAIN[_color, _sq] if _atype == 0 else KNIGHT_ATTACKS_TRAIN[_sq]
            ATTACK_MASK[_color, _atype, _sq] = _mask
            _squares = [b for b in range(64) if (_mask >> b) & 1]
            ATTACK_N[_color, _atype, _sq] = len(_squares)
            ATTACK_SQ[_color, _atype, _sq, :len(_squares)] = _squares
# King bucket of the perspective-oriented own king square (index = rank * 8 + file, rank 1 first), used for
# 16 input buckets. Files e-h mirror files a-d, so with --mirror only the a-d half is ever looked up.
LAYOUT_16 = (
    0, 1, 2, 3, 3, 2, 1, 0,
    4, 5, 6, 7, 7, 6, 5, 4,
    8, 9, 10, 11, 11, 10, 9, 8,
    12, 12, 13, 13, 13, 13, 12, 12,
    14, 14, 15, 15, 15, 15, 14, 14,
    14, 14, 15, 15, 15, 15, 14, 14,
    14, 14, 15, 15, 15, 15, 14, 14,
    14, 14, 15, 15, 15, 15, 14, 14,
)
CHECK_FENS = [
    "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "r1bq1rk1/pp2bppp/2n1pn2/2pp4/3P4/2PBPN2/PP1N1PPP/R2QK2R w KQ - 0 8",
    "2r3k1/pp3ppp/4p3/3pP3/3P4/P1R2N2/1q3PPP/3Q2K1 b - - 0 1",
    "8/8/8/4k3/8/8/3QK3/8 w - - 0 1",
]


def sane(rec):
    occ = np.ascontiguousarray(rec["occ"]).view(np.uint8).reshape(len(rec), 8)
    ok = np.unpackbits(occ, axis=1).sum(1) <= 32
    if not ok.all():
        print(f"dropped {int((~ok).sum()):,} impossible records (more than 32 pieces)", flush=True)
        return rec[ok]
    return rec


def load_records(patterns, max_positions=0):
    files = sorted({f for p in patterns for f in glob.glob(p, recursive=True)})
    if not files:
        raise SystemExit(f"no data files match {patterns}")
    data = sane(np.concatenate([np.fromfile(f, dtype=RECORD) for f in files]))
    print(f"loaded {len(data):,} positions from {len(files)} file(s)", flush=True)
    if max_positions and len(data) > max_positions:
        data = data[np.random.default_rng(0).permutation(len(data))[:max_positions]]
    return data


class FeatureSet:
    """Input and output bucket configuration (NXNN v2/v3/v4, docs/nnue-v3.md, nnue-v4.md).

    Feature of a piece for a perspective p (0 = White, 1 = Black) with own king on square k:
        x = (56 if p else 0) ^ (7 if mirror and file(k) >= 4 else 0)
        index = layout[k ^ x] * 768 + (0 if piece is p's else 384) + piece_type * 64 + (square ^ x)
    Output bucket: min((number of pieces - 2) // 4, output_buckets - 1).

    v3/v4 add a sparse branch (pawn pairs or threats) with its own input dimension and hidden width.
    The branch kind is stored in the network file: BLOCK_PAWN_PAIRS (v3) or BLOCK_THREATS (v4).
    """

    BLOCK_NONE = 0
    BLOCK_PAWN_PAIRS = 1
    BLOCK_THREATS = 2

    def __init__(self, input_buckets=1, output_buckets=1, mirror=False, layout=None,
                 block_kind=BLOCK_NONE, block_inputs=0, block_hidden=0):
        if layout is None:
            if input_buckets not in (1, 16):
                raise ValueError(f"no default king layout for {input_buckets} input buckets")
            layout = LAYOUT_16 if input_buckets == 16 else (0,) * 64
        layout = tuple(int(b) for b in layout)
        if len(layout) != 64 or min(layout) < 0 or max(layout) >= input_buckets:
            raise ValueError(f"bad king layout for {input_buckets} input buckets")
        if output_buckets not in (1, 8):
            raise ValueError("output_buckets must be 1 or 8")
        if block_kind == self.BLOCK_PAWN_PAIRS and block_inputs != 1536:
            raise ValueError("pawn-pair block requires 1536 inputs")
        if block_kind == self.BLOCK_THREATS and block_inputs != 648:
            raise ValueError("threat block requires 648 inputs")
        if (block_inputs == 0) != (block_hidden == 0):
            raise ValueError("block_inputs and block_hidden must both be zero or both non-zero")
        if block_hidden > 256 or (block_hidden > 0 and block_hidden % 16 != 0):
            raise ValueError("block_hidden must be 0 or a multiple of 16 up to 256")
        self.input_buckets, self.output_buckets, self.mirror, self.layout = input_buckets, output_buckets, bool(mirror), layout
        self.block_kind, self.block_inputs, self.block_hidden = block_kind, block_inputs, block_hidden
        self.inputs = PAD * input_buckets
        self.table = np.array(layout, np.int16)

    @property
    def v2(self):
        return self.input_buckets > 1 or self.output_buckets > 1 or self.mirror

    @property
    def v3(self):
        return self.block_kind == self.BLOCK_PAWN_PAIRS

    @property
    def v4(self):
        return self.block_kind == self.BLOCK_THREATS

    def key(self):
        return self.input_buckets, self.output_buckets, self.mirror, self.layout, self.block_kind, self.block_inputs, self.block_hidden

    def describe(self):
        if not self.v2 and not self.v3 and not self.v4:
            return "NXNN v1"
        parts = []
        if self.v2:
            parts.append(f"NXNN v2, {self.input_buckets} input bucket{'s' if self.input_buckets > 1 else ''}"
                         f"{' mirrored' if self.mirror else ''}, {self.output_buckets} output bucket{'s' if self.output_buckets > 1 else ''}")
        if self.v3:
            parts.append(f"v3 pawn-pair branch ({self.block_hidden})")
        if self.v4:
            parts.append(f"v4 threat branch ({self.block_hidden})")
        return "; ".join(parts)

    @classmethod
    def from_state(cls, state):
        if "nnue_config" not in state:
            return cls()
        version, ib, ob, flags = (int(x) for x in state["nnue_config"][:4])
        if version == 2:
            if flags & ~1:
                raise SystemExit(f"unsupported checkpoint configuration {[version, ib, ob, flags]}")
            return cls(ib, ob, bool(flags & 1), [int(x) for x in state["nnue_layout"]])
        if version in (3, 4):
            # v3/v4: [version, ib, ob, flags, block_inputs, block_hidden]
            if len(state["nnue_config"]) < 6:
                raise SystemExit(f"v3/v4 checkpoint missing block config: {state['nnue_config']}")
            block_inputs = int(state["nnue_config"][4])
            block_hidden = int(state["nnue_config"][5])
            if flags & ~1:
                raise SystemExit(f"unsupported checkpoint flags {flags}")
            block_kind = cls.BLOCK_PAWN_PAIRS if version == 3 else cls.BLOCK_THREATS
            return cls(ib, ob, bool(flags & 1), [int(x) for x in state["nnue_layout"]],
                       block_kind, block_inputs, block_hidden)
        raise SystemExit(f"unsupported checkpoint version {version}")

    def orient(self, persp, king):
        """Square XOR for perspectives `persp` with own kings on `king` (int16 NumPy arrays)."""
        x = persp * np.int16(56)
        if self.mirror:
            x = x ^ (((king & 7) >= 4) * np.int16(7))
        return x


def out_buckets(rec, fs):
    """Output bucket of every record, or None for single-output networks."""
    if fs.output_buckets == 1:
        return None
    occ = np.ascontiguousarray(rec["occ"]).view(np.uint8).reshape(len(rec), 8)
    pieces = np.unpackbits(occ, axis=1).sum(1, dtype=np.int16)
    return np.clip((pieces - 2) // 4, 0, fs.output_buckets - 1).astype(np.uint8)


def decode(rec, chunk=500_000, fs=None):
    fs = fs or FeatureSet()
    n = len(rec)
    us = np.full((n, 32), fs.inputs, np.int16)
    them = np.full((n, 32), fs.inputs, np.int16)
    for start in range(0, n, chunk):
        r = rec[start:start + chunk]
        m = len(r)
        occ = np.ascontiguousarray(r["occ"]).view(np.uint8).reshape(m, 8)
        bits = np.unpackbits(occ, axis=1, bitorder="little").astype(bool)
        nibbles = np.empty((m, 32), np.uint8)
        nibbles[:, 0::2] = r["pcs"] & 15
        nibbles[:, 1::2] = r["pcs"] >> 4
        slot = np.cumsum(bits, axis=1, dtype=np.int16) - 1
        rows, squares = np.nonzero(bits)
        slots = slot[rows, squares]
        codes = nibbles[rows, slots].astype(np.int16)
        color, ptype = codes // 6, codes % 6
        stm = r["stm"][rows].astype(np.int16)
        squares = squares.astype(np.int16)

        def feature(persp):
            relative = (color != persp).astype(np.int16) * 384
            return relative + ptype * 64 + np.where(persp == 0, squares, squares ^ 56)

        if fs.input_buckets > 1 or fs.mirror:
            kings = np.zeros((m, 2), np.int16)
            is_king = ptype == 5
            kings[rows[is_king], color[is_king]] = squares[is_king]

            def feature(persp):  # noqa: F811 - the bucketed version of the feature above
                king = kings[rows, persp]
                x = fs.orient(persp, king)
                relative = (color != persp).astype(np.int16) * 384
                return fs.table[king ^ x] * np.int16(PAD) + relative + ptype * 64 + (squares ^ x)

        us[start + rows, slots] = feature(stm)
        them[start + rows, slots] = feature(1 - stm)
    return us, them


# Threat features decode (NXNN v4). Enumerates active pawn/knight -> victim pairs exactly as the engine does.
# Returns (us_threats, them_threats) where each is (n, THREAT_MAX) int16 array padded with THREAT_INPUTS.
BIT = np.array([1 << i for i in range(64)], dtype=np.uint64)
SHIFT = np.arange(64, dtype=np.uint64)


def _no_pairs():
    empty = np.zeros(0, np.int16)
    return empty, empty, empty, empty.astype(np.uint8), empty.astype(np.uint8), empty.astype(np.uint8)


def _threat_pairs_from(rows, squares, codes, codes_sq, occ):
    """Attacker-centric pairs from already-decoded occupied squares (rows, squares) and their piece codes."""
    ptype = codes % 6
    # Only pawns and knights attack (the engine's threat_victims returns 0 for every other piece type, so slider
    # threats are never active).
    is_att = (ptype == 0) | (ptype == 1)
    a_row, a_sq, a_code = rows[is_att], squares[is_att], codes[is_att]
    if not len(a_row):
        return _no_pairs()
    a_col = (a_code // 6).astype(np.int64)
    a_typ = (a_code % 6).astype(np.int64)
    enemy = occ[a_row, a_col ^ 1]                               # [n] enemy bitboard per attacker
    vmasks = ATTACK_MASK[a_col, a_typ, a_sq] & enemy            # [n] enemy pieces attacked by each attacker
    sel = vmasks != 0
    if not sel.any():
        return _no_pairs()
    a_row, a_sq, a_col, a_typ, vmasks = (x[sel] for x in (a_row, a_sq, a_col, a_typ, vmasks))
    attack_sqs = ATTACK_SQ[a_col, a_typ, a_sq]                  # [n][8], padded with square 0
    valid = np.arange(8, dtype=np.int8)[None, :] < ATTACK_N[a_col, a_typ, a_sq][:, None]
    hit = ((vmasks[:, None] >> attack_sqs.astype(np.uint64)) & np.uint64(1)).astype(bool) & valid
    ii, kk = np.nonzero(hit)
    if not len(ii):
        return _no_pairs()
    a_row = a_row[ii]
    a_sq = a_sq[ii].astype(np.int16)
    v_sq = attack_sqs[ii, kk].astype(np.int16)
    a_col = a_col[ii].astype(np.uint8)
    a_typ = a_typ[ii].astype(np.uint8)
    v_typ = (codes_sq[a_row, v_sq] % 6).astype(np.uint8)
    order = np.lexsort((v_sq, a_sq, a_col))  # colour, attacker square, victim square (engine order)
    return a_row[order], a_sq[order], v_sq[order], a_col[order], a_typ[order], v_typ[order]


def threat_pairs(codes_sq, occ, m):
    """Active pawn/knight -> victim pairs of a batch, independent of perspective.

    codes_sq [m][64] uint8 piece code (colour * 6 + type, 0 = empty), occ [m][2] uint64 occupancy per colour.
    Returns (rows, att_sq, vic_sq, att_color, att_type, vic_type) with one entry per active pair, in a deterministic
    order (attack class, attacker square, victim square) that matches the engine's `threat_active`.
    """
    occ_all = occ[:, 0] | occ[:, 1]
    occupied = ((occ_all[:, None] >> SHIFT[None, :]) & np.uint64(1)).astype(bool)
    rows, squares = np.nonzero(occupied)
    if not len(rows):
        return _no_pairs()
    codes = codes_sq[rows, squares]
    return _threat_pairs_from(rows, squares, codes, codes_sq, occ)


def threat_features(pairs, persp, x):
    """Threat feature indices of the pairs for perspective `persp` with square XOR `x` (int16 arrays)."""
    rows, att, vic, acolor, atype, vtype = pairs
    xx = np.asarray(x)[rows] if np.ndim(x) else x
    af, ar = (att ^ xx) & 7, (att ^ xx) >> 3
    vf, vr = (vic ^ xx) & 7, (vic ^ xx) >> 3
    df = np.clip(vf - af, -1, 1) + 1
    dr = np.clip(vr - ar, -1, 1) + 1
    return rows, (((acolor != persp).astype(np.int16) * 6 + atype) * 6 + vtype) * 9 + df * 3 + dr


def pack_threats(rows, feats, n, out, offset=0):
    """Scatters (rows, feats) into out [n][THREAT_MAX], clipping at THREAT_MAX features per position."""
    if not len(rows):
        return
    order = np.argsort(rows, kind="stable")
    rows, feats = rows[order], feats[order]
    counts = np.bincount(rows, minlength=n)
    rank = np.arange(len(rows)) - (np.cumsum(counts) - counts)[rows]
    keep = rank < THREAT_MAX
    out[rows[keep] + offset, rank[keep]] = feats[keep]


def decode_threats(rec, chunk=250_000, fs=None):
    """NXNN v4 threat features of datagen records: (us_thr, them_thr), each [n][THREAT_MAX] int16 padded with
    THREAT_INPUTS. Identical to the engine's threat_active for both perspectives."""
    fs = fs or FeatureSet()
    n = len(rec)
    us = np.full((n, THREAT_MAX), THREAT_INPUTS, np.int16)
    them = np.full((n, THREAT_MAX), THREAT_INPUTS, np.int16)
    for start in range(0, n, chunk):
        r = rec[start:start + chunk]
        m = len(r)
        bits = np.unpackbits(np.ascontiguousarray(r["occ"]).view(np.uint8).reshape(m, 8), axis=1,
                             bitorder="little").astype(bool)
        nibbles = np.empty((m, 32), np.uint8)
        nibbles[:, 0::2] = r["pcs"] & 15
        nibbles[:, 1::2] = r["pcs"] >> 4
        slot = np.cumsum(bits, axis=1, dtype=np.int16) - 1
        rows, squares = np.nonzero(bits)
        codes = nibbles[rows, slot[rows, squares]]
        codes_sq = np.zeros((m, 64), np.uint8)
        codes_sq[rows, squares] = codes
        occ = np.zeros((m, 2), np.uint64)
        np.bitwise_or.at(occ, (rows, (codes // 6).astype(np.int64)), BIT[squares])
        kings = np.zeros((m, 2), np.int16)
        is_king = codes % 6 == 5
        kings[rows[is_king], codes[is_king] // 6] = squares[is_king]
        pairs = threat_pairs(codes_sq, occ, m)
        stm = r["stm"].astype(np.int16)
        for persp in (0, 1):
            x = fs.orient(persp, kings[:, persp])
            pr, feats = threat_features(pairs, persp, x)
            mine = stm[pr] == persp  # the side to move owns the "us" half, like the piece features
            pack_threats(pr[mine], feats[mine], m, us, start)
            pack_threats(pr[~mine], feats[~mine], m, them, start)
    return us, them


def fen_threats(fen, fs=None):
    """Threat features of a single FEN as (us, them) lists of indices (perspective 0 and 1), engine order."""
    fs = fs or FeatureSet()
    side, pieces = fen_pieces(fen)
    codes_sq = np.zeros((1, 64), np.uint8)
    occ = np.zeros((1, 2), np.uint64)
    for color, ptype, sq in pieces:
        codes_sq[0, sq] = color * 6 + ptype
        occ[0, color] |= BIT[sq]
    pairs = threat_pairs(codes_sq, occ, 1)
    out = [[], []]
    for persp in (0, 1):
        king = next(sq for color, ptype, sq in pieces if ptype == 5 and color == persp)
        x = int(np.asarray(fs.orient(persp, np.array([king], np.int16))).reshape(-1)[0])
        _, feats = threat_features(pairs, persp, x)
        out[persp] = feats.tolist()
    return out[side], out[side ^ 1]  # side to move first, like fen_features


def targets(rec, wdl):
    stm = rec["stm"].astype(np.float32)
    score = rec["score"].astype(np.float32) * (1 - 2 * stm)
    result = rec["result"].astype(np.float32) / 2
    result = np.where(stm == 0, result, 1 - result)
    w = np.where(rec["spare"] & 1, np.float32(0), np.float32(wdl))
    return (w * result + (1 - w) / (1 + np.exp(-score / SCALE))).astype(np.float32)


class NNUE(nn.Module):
    def __init__(self, hidden, fs=None):
        super().__init__()
        fs = fs or FeatureSet()
        self.hidden = hidden
        self.fs = fs
        self.inputs = fs.inputs
        self.ft = nn.EmbeddingBag(self.inputs + 1, hidden, mode="sum", padding_idx=self.inputs)
        self.ft_bias = nn.Parameter(torch.zeros(hidden))
        # v3/v4 sparse branch: separate embedding for the sparse features
        self.block_kind = fs.block_kind
        self.block_inputs = fs.block_inputs
        self.block_hidden = fs.block_hidden
        if fs.block_kind != FeatureSet.BLOCK_NONE:
            self.block_ft = nn.EmbeddingBag(fs.block_inputs + 1, fs.block_hidden, mode="sum", padding_idx=fs.block_inputs)
            self.block_ft_bias = nn.Parameter(torch.zeros(fs.block_hidden))
            # Output layer has 2*hidden + 2*block_hidden columns per bucket
            self.out = nn.Linear(2 * hidden + 2 * fs.block_hidden, fs.output_buckets)
            with torch.no_grad():
                self.block_ft.weight.normal_(0.0, 0.05)
                self.block_ft.weight[fs.block_inputs].zero_()
        else:
            self.out = nn.Linear(2 * hidden, fs.output_buckets)
        with torch.no_grad():
            self.ft.weight.normal_(0.0, 0.05)
            self.ft.weight[self.inputs].zero_()
        # Register config for checkpoint compatibility
        if fs.v2 or fs.v3 or fs.v4:
            ver = 4 if fs.v4 else 3 if fs.v3 else 2
            self.register_buffer("nnue_config", torch.tensor(
                [ver, fs.input_buckets, fs.output_buckets, int(fs.mirror), fs.block_inputs, fs.block_hidden], dtype=torch.int32))
            self.register_buffer("nnue_layout", torch.tensor(fs.layout, dtype=torch.int32))

    def forward(self, us, them, bucket=None, us_block=None, them_block=None):
        a = (self.ft(us) + self.ft_bias).clamp(0, 1).square()
        b = (self.ft(them) + self.ft_bias).clamp(0, 1).square()
        if self.block_kind != FeatureSet.BLOCK_NONE:
            assert us_block is not None and them_block is not None
            ab = (self.block_ft(us_block) + self.block_ft_bias).clamp(0, 1).square()
            bb = (self.block_ft(them_block) + self.block_ft_bias).clamp(0, 1).square()
            out = self.out(torch.cat([a, b, ab, bb], dim=1))
        else:
            out = self.out(torch.cat([a, b], dim=1))
        if out.shape[1] == 1:
            return out.squeeze(1)
        return out.gather(1, bucket.view(-1, 1)).squeeze(1)

    def clip(self):
        with torch.no_grad():
            self.ft.weight.clamp_(-1.98, 1.98)
            if self.block_kind != FeatureSet.BLOCK_NONE:
                self.block_ft.weight.clamp_(-1.98, 1.98)
            self.out.weight.clamp_(-1.98, 1.98)


def model_from_state(state):
    """Builds the v1 or v2 network a state dict describes and loads it."""
    model = NNUE(int(state["ft_bias"].shape[0]), FeatureSet.from_state(state))
    model.load_state_dict(state)
    return model


def require_same_shape(state, model, what):
    fs, hidden = FeatureSet.from_state(state), int(state["ft_bias"].shape[0])
    if fs.key() != model.fs.key() or hidden != model.hidden:
        raise SystemExit(f"{what} holds {fs.describe()} with hidden {hidden}, but the options describe "
                         f"{model.fs.describe()} with hidden {model.hidden}")


def flip_files(w):
    """768-row feature weights (NumPy or torch) mirrored left-right: row of square s <- row of square s ^ 7."""
    shaped = w.reshape(2, 6, 8, 8, -1)
    return (shaped[:, :, :, ::-1] if isinstance(w, np.ndarray) else shaped.flip(3)).reshape(PAD, -1)


def warm_start(model, state, flip=False, branch_init=0.05):
    """Initialises a bucketed network from a v1 checkpoint (768 inputs, one output): every input bucket gets a copy
    of the v1 feature weights and every output bucket a copy of the v1 output layer. Without mirroring the result
    computes exactly the v1 function. With mirroring it is exact for sides whose king is on files a-d; flip=True
    copies the weights mirrored left-right instead, which makes it exact for sides whose king is on files e-h (the
    usual case). A v2/v3/v4 checkpoint of the same shape is loaded as it is. A v1 or v2 checkpoint can also warm
    start a v3/v4 network with the same buckets and hidden size: the piece part is copied, the sparse branch is
    seeded with N(0, branch_init) rows and the branch output columns are zeroed. The result evaluates exactly like
    the source at step 0 (the branch contributes nothing), but the branch is not dead: its SCReLU activations are
    non-zero, so the output columns have a gradient from the first step. Zero branch weights *and* zero output
    columns would give act = 0 and SCReLU'(0) = 0, freezing the whole branch forever."""
    if "nnue_config" in state:
        src = FeatureSet.from_state(state)
        hidden = int(state["ft_bias"].shape[0])
        if hidden != model.hidden:
            raise SystemExit(f"the --init-from checkpoint has hidden {hidden}, not {model.hidden}")
        geom = (src.input_buckets, src.output_buckets, src.mirror, src.layout)
        if geom != (model.fs.input_buckets, model.fs.output_buckets, model.fs.mirror, model.fs.layout):
            require_same_shape(state, model, "the --init-from checkpoint")
        same_branch = (src.block_kind, src.block_inputs, src.block_hidden) == (
            model.fs.block_kind, model.fs.block_inputs, model.fs.block_hidden)
        if same_branch:
            model.load_state_dict(state)
            return f"v{int(state['nnue_config'][0])} checkpoint loaded as is"
        if model.fs.block_kind == FeatureSet.BLOCK_NONE or src.block_kind != FeatureSet.BLOCK_NONE:
            raise SystemExit(f"the --init-from checkpoint is {src.describe()} and cannot warm start "
                             f"{model.fs.describe()}")
        with torch.no_grad():
            model.ft.weight.copy_(state["ft.weight"])
            model.ft_bias.copy_(state["ft_bias"])
            model.out.weight[:, :2 * hidden].copy_(state["out.weight"])
            model.out.bias.copy_(state["out.bias"])
            # The branch must not be dead: with zero output columns the branch's contribution is exactly zero (so
            # the network evaluates exactly like the source), while the SCReLU output act is non-zero, which gives
            # the output columns an immediate gradient (d loss / d out = act^2). Zero weights and zero bias would
            # give act = 0 and SCReLU'(0) = 0, freezing the whole branch forever.
            model.out.weight[:, 2 * hidden:].zero_()
            model.block_ft.weight.normal_(0.0, branch_init)
            model.block_ft.weight[model.block_inputs].zero_()
            model.block_ft_bias.zero_()
        return (f"v{int(state['nnue_config'][0])} piece part copied; {model.fs.describe()} branch seeded "
                f"with N(0, {branch_init}) rows and zero output columns (exact source function at step 0)")
    hidden = int(state["ft_bias"].shape[0])
    if hidden != model.hidden:
        raise SystemExit(f"the --init-from checkpoint has hidden {hidden}, not {model.hidden}; "
                         f"widen it first with tools/widen.py")
    if flip and not model.fs.mirror:
        raise SystemExit("a flipped warm start only makes sense with mirroring")
    with torch.no_grad():
        w = state["ft.weight"][:PAD].to(model.ft.weight.dtype)
        if flip:
            w = flip_files(w)
        for b in range(model.fs.input_buckets):
            model.ft.weight[b * PAD:(b + 1) * PAD] = w
        model.ft.weight[model.inputs].zero_()
        model.ft_bias.copy_(state["ft_bias"])
        # Output layer: copy v1 weights to piece part, zero the sparse branch part
        ow = state["out.weight"][0].to(model.out.weight.dtype)  # [2*H]
        ob = state["out.bias"][0].to(model.out.bias.dtype)
        if model.fs.block_kind != FeatureSet.BLOCK_NONE:
            # Model's out.weight is [OB][2*H + 2*block_hidden]
            for b in range(model.fs.output_buckets):
                model.out.weight[b, :2*hidden] = ow
                model.out.weight[b, 2*hidden:] = 0
            model.out.bias[:] = ob
        else:
            model.out.weight.copy_(ow.reshape(1, -1).expand_as(model.out.weight))
            model.out.bias.copy_(ob.reshape(1).expand_as(model.out.bias))
        # Zero the sparse branch output columns (exact source function at step 0) but seed the branch weights so the
        # SCReLU activations are non-zero and the branch can learn (see the docstring).
        if model.fs.block_kind != FeatureSet.BLOCK_NONE:
            model.block_ft.weight.normal_(0.0, branch_init)
            model.block_ft.weight[model.block_inputs].zero_()
            model.block_ft_bias.zero_()
    return (f"v1 weights{' mirrored left-right' if flip else ''} copied into {model.fs.input_buckets} input and "
            f"{model.fs.output_buckets} output bucket(s); "
            + (f"sparse branch seeded with N(0, {branch_init}) rows and zero output columns"
               if model.fs.block_kind != FeatureSet.BLOCK_NONE else "no branch"))


def quantize(model):
    if model.fs.block_kind == FeatureSet.BLOCK_NONE:
        if not model.fs.v2:
            ft_w = model.ft.weight.detach().cpu().double()[:768]
            q = lambda t, s: torch.round(t * s).clamp(-32767, 32767).to(torch.int16).numpy()
            return (q(ft_w, QA), q(model.ft_bias.detach().cpu().double(), QA),
                    q(model.out.weight.detach().cpu().double()[0], QB),
                    int(round(float(model.out.bias.detach().cpu()[0]) * QA * QB)))
        # v2: same rounding, in row chunks so that big networks do not need a float64 copy of every weight at once.
        # Returns ft_w [inputs][H], ft_b [H], out_w [OB][2H] (within +-127), out_b [OB].
        q = lambda t, s, lim: torch.round(t.detach().cpu().double() * s).clamp(-lim, lim).to(torch.int16).numpy()
        w = model.ft.weight
        ft_w = np.empty((model.inputs, model.hidden), np.int16)
        for s in range(0, model.inputs, 1024):
            ft_w[s:s + 1024] = q(w[s:min(model.inputs, s + 1024)], QA, 32767)
        out_b = np.array([int(round(float(b) * QA * QB)) for b in model.out.bias.detach().cpu()], np.int64)
        return ft_w, q(model.ft_bias, QA, 32767), q(model.out.weight, QB, 127), out_b
    # v3/v4: sparse branch
    q = lambda t, s, lim: torch.round(t.detach().cpu().double() * s).clamp(-lim, lim).to(torch.int16).numpy()
    w = model.ft.weight
    ft_w = np.empty((model.inputs, model.hidden), np.int16)
    for s in range(0, model.inputs, 1024):
        ft_w[s:s + 1024] = q(w[s:min(model.inputs, s + 1024)], QA, 32767)
    ft_b = q(model.ft_bias, QA, 32767)
    bw = model.block_ft.weight
    block_w = np.empty((model.block_inputs, model.block_hidden), np.int16)
    for s in range(0, model.block_inputs, 1024):
        block_w[s:s + 1024] = q(bw[s:min(model.block_inputs, s + 1024)], QA, 32767)
    block_b = q(model.block_ft_bias, QA, 32767)
    # Output layer: [OB][2*H + 2*block_hidden]
    out_b = np.array([int(round(float(b) * QA * QB)) for b in model.out.bias.detach().cpu()], np.int64)
    return ft_w, ft_b, block_w, block_b, q(model.out.weight, QB, 127), out_b


def export(model, path, q=None):
    if model.fs.block_kind != FeatureSet.BLOCK_NONE:
        export_v34(path, model.hidden, model.fs, *quantize(model) if q is None else q)
        return
    ft_w, ft_b, out_w, out_b = q if q is not None else quantize(model)
    if model.fs.v2:
        export_v2(path, model.hidden, model.fs, ft_w, ft_b, out_w, out_b)
        return
    with open(path, "wb") as f:
        f.write(b"NXNN")
        f.write(struct.pack("<III", 1, model.hidden, 0))
        for arr in (ft_w, ft_b, out_w):
            f.write(arr.astype("<i2").tobytes())
        f.write(struct.pack("<i", out_b))
    print(f"wrote {path} (hidden {model.hidden})", flush=True)


def export_v34(path, hidden, fs, ft_w, ft_b, block_w, block_b, out_w, out_b):
    """Writes an NXNN v3 (pawn pairs) or v4 (threats) file from quantized arrays."""
    ver = 3 if fs.block_kind == FeatureSet.BLOCK_PAWN_PAIRS else 4
    assert ft_w.shape == (fs.inputs, hidden) and ft_b.shape == (hidden,)
    assert block_w.shape == (fs.block_inputs, fs.block_hidden) and block_b.shape == (fs.block_hidden,)
    assert out_w.shape == (fs.output_buckets, 2 * hidden + 2 * fs.block_hidden) and len(out_b) == fs.output_buckets
    assert int(np.abs(out_w).max(initial=0)) <= 127, "output weights must fit the engine's AVX2 path"
    with open(path, "wb") as f:
        f.write(b"NXNN")
        f.write(struct.pack("<IIIIIII", ver, hidden, fs.input_buckets, fs.output_buckets,
                           int(fs.mirror), fs.block_inputs, fs.block_hidden))
        f.write(bytes(fs.layout))
        for arr, dtype in ((ft_w, "<i2"), (ft_b, "<i2"), (block_w, "<i2"), (block_b, "<i2"),
                           (out_w, "<i2"), (np.asarray(out_b), "<i4")):
            f.write(np.ascontiguousarray(arr, dtype=dtype).data)
    print(f"wrote {path} ({fs.describe()}, hidden {hidden})", flush=True)


def export_v2(path, hidden, fs, ft_w, ft_b, out_w, out_b):
    """Writes an NXNN v2 file (docs/nnue-v2.md) from quantized arrays."""
    assert ft_w.shape == (fs.inputs, hidden) and ft_b.shape == (hidden,)
    assert out_w.shape == (fs.output_buckets, 2 * hidden) and len(out_b) == fs.output_buckets
    assert int(np.abs(out_w).max(initial=0)) <= 127, "output weights must fit the engine's AVX2 path"
    with open(path, "wb") as f:
        f.write(b"NXNN")
        f.write(struct.pack("<IIIII", 2, hidden, fs.input_buckets, fs.output_buckets, int(fs.mirror)))
        f.write(bytes(fs.layout))
        for arr, dtype in ((ft_w, "<i2"), (ft_b, "<i2"), (out_w, "<i2"), (np.asarray(out_b), "<i4")):
            f.write(np.ascontiguousarray(arr, dtype=dtype).data)
    print(f"wrote {path} ({fs.describe()}, hidden {hidden})", flush=True)


def read_nnue(path):
    """Reads an NXNN v1, v2, v3, or v4 file: (hidden, FeatureSet, ft_w, ft_b, out_w, out_b, [block_w, block_b])."""
    with open(path, "rb") as f:
        magic, version = f.read(4), struct.unpack("<I", f.read(4))[0]
        if magic != b"NXNN" or version not in (1, 2, 3, 4):
            raise SystemExit(f"{path}: not an NXNN v1/v2/v3/v4 network")
        if version == 1:
            hidden, _ = struct.unpack("<II", f.read(8))
            fs = FeatureSet()
        elif version == 2:
            hidden, ib, ob, flags = struct.unpack("<IIII", f.read(16))
            fs = FeatureSet(ib, ob, bool(flags & 1), list(f.read(64)))
        else:  # v3 or v4
            hidden, ib, ob, flags, block_inputs, block_hidden = struct.unpack("<IIIIII", f.read(24))
            fs = FeatureSet(ib, ob, bool(flags & 1), list(f.read(64)),
                           FeatureSet.BLOCK_PAWN_PAIRS if version == 3 else FeatureSet.BLOCK_THREATS,
                           block_inputs, block_hidden)
        ft_w = np.fromfile(f, "<i2", fs.inputs * hidden).reshape(fs.inputs, hidden)
        ft_b = np.fromfile(f, "<i2", hidden)
        if fs.block_kind != FeatureSet.BLOCK_NONE:
            block_w = np.fromfile(f, "<i2", fs.block_inputs * fs.block_hidden).reshape(fs.block_inputs, fs.block_hidden)
            block_b = np.fromfile(f, "<i2", fs.block_hidden)
            out_w = np.fromfile(f, "<i2", fs.output_buckets * (2 * hidden + 2 * fs.block_hidden)).reshape(fs.output_buckets, 2 * hidden + 2 * fs.block_hidden)
        else:
            block_w = block_b = None
            out_w = np.fromfile(f, "<i2", fs.output_buckets * 2 * hidden).reshape(fs.output_buckets, 2 * hidden)
        out_b = np.fromfile(f, "<i4", fs.output_buckets)
        if len(out_b) != fs.output_buckets or f.read(1):
            raise SystemExit(f"{path}: size does not match its header")
    return hidden, fs, ft_w, ft_b, out_w, out_b, block_w, block_b


def trunc_div(a, b):
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def fen_pieces(fen):
    """(side to move, [(color, piece type, square)]) of a FEN."""
    placement, side = fen.split()[:2]
    pieces, rank, file = [], 7, 0
    for ch in placement:
        if ch == "/":
            rank, file = rank - 1, 0
        elif ch.isdigit():
            file += int(ch)
        else:
            code = "PNBRQKpnbrqk".index(ch)
            pieces.append((code // 6, code % 6, rank * 8 + file))
            file += 1
    return (0 if side == "w" else 1), pieces


def fen_features(fen, fs=None):
    fs = fs or FeatureSet()
    if not fs.v2:
        placement, side = fen.split()[:2]
        stm = 0 if side == "w" else 1
        us, them, rank, file = [], [], 7, 0
        for ch in placement:
            if ch == "/":
                rank, file = rank - 1, 0
            elif ch.isdigit():
                file += int(ch)
            else:
                code = "PNBRQKpnbrqk".index(ch)
                color, ptype, sq = code // 6, code % 6, rank * 8 + file
                feat = lambda p: (0 if color == p else 384) + ptype * 64 + (sq if p == 0 else sq ^ 56)
                us.append(feat(stm))
                them.append(feat(1 - stm))
                file += 1
        return us, them
    # Written independently of decode() on purpose; tools/nnue_parity.py checks that the two agree.
    stm, pieces = fen_pieces(fen)
    kings = {color: sq for color, ptype, sq in pieces if ptype == 5}

    def side_features(p):
        king = kings.get(p, 0)
        x = (56 if p == 1 else 0) ^ (7 if fs.mirror and king % 8 >= 4 else 0)
        base = fs.layout[king ^ x] * PAD
        return [base + (0 if color == p else 384) + ptype * 64 + (sq ^ x) for color, ptype, sq in pieces]

    return side_features(stm), side_features(1 - stm)


def fen_bucket(fen, fs=None):
    fs = fs or FeatureSet()
    n = len(fen_pieces(fen)[1])
    return min(max((n - 2) // 4, 0), fs.output_buckets - 1)


def quantized_eval(q, fen, fs=None):
    """The engine's integer evaluation of a FEN (side to move's point of view), from quantize() output."""
    fs = fs or FeatureSet()
    if fs.block_kind != FeatureSet.BLOCK_NONE:
        ft_w, ft_b, block_w, block_b, out_w, out_b = q
    else:
        ft_w, ft_b, out_w, out_b = q
    if not fs.v2 and fs.block_kind == FeatureSet.BLOCK_NONE:
        ft_w, ft_b, out_w = (a.astype(np.int64) for a in (ft_w, ft_b, out_w))
        h = len(ft_b)
        us, them = fen_features(fen)
        x = np.clip(ft_b + ft_w[us].sum(0), 0, QA)
        y = np.clip(ft_b + ft_w[them].sum(0), 0, QA)
        total = int((x * x * out_w[:h]).sum() + (y * y * out_w[h:]).sum())
        return trunc_div((trunc_div(total, QA) + out_b) * SCALE, QA * QB)
    h = len(ft_b)
    us, them = fen_features(fen, fs)
    b = fen_bucket(fen, fs)
    bias = ft_b.astype(np.int64)
    w = out_w[b].astype(np.int64)
    x = np.clip(bias + ft_w[us].astype(np.int64).sum(0), 0, QA)
    y = np.clip(bias + ft_w[them].astype(np.int64).sum(0), 0, QA)
    total = int((x * x * w[:h]).sum() + (y * y * w[h:2*h]).sum())
    if fs.block_kind != FeatureSet.BLOCK_NONE:
        # The branch vector is bias + active rows, applied SCReLU, dotted with the last 2*block_hidden columns.
        pph = fs.block_hidden
        bb = block_b.astype(np.int64)
        thr = fen_threats(fen, fs)
        for persp in (0, 1):
            acc = bb + block_w[thr[persp]].astype(np.int64).sum(0) if thr[persp] else bb.copy()
            act = np.clip(acc, 0, QA)
            cols = w[2 * h + persp * pph:2 * h + (persp + 1) * pph]
            total += int((act * act * cols).sum())
    return trunc_div((trunc_div(total, QA) + int(out_b[b])) * SCALE, QA * QB)


def float_eval(model, fen):
    """The float network's evaluation of a FEN in centipawns."""
    dev = model.ft_bias.device
    u, t = fen_features(fen, model.fs)
    pad = lambda f: torch.tensor([f + [model.inputs] * (32 - len(f))], device=dev)
    bucket = torch.tensor([fen_bucket(fen, model.fs)], device=dev)
    if model.fs.block_kind != FeatureSet.BLOCK_NONE:
        thr = fen_threats(fen, model.fs)
        blk = lambda f: torch.tensor([f + [model.fs.block_inputs] * (THREAT_MAX - len(f))], dtype=torch.long, device=dev)
        with torch.no_grad():
            return float(model(pad(u), pad(t), bucket, blk(thr[0]), blk(thr[1]))[0]) * SCALE
    with torch.no_grad():
        return float(model(pad(u), pad(t), bucket)[0]) * SCALE


def self_check(model, q, fens=CHECK_FENS):
    """Prints the quantized and float evaluations of a few positions (the export self-check)."""
    worst = 0.0
    for fen in fens:
        qv, fv = quantized_eval(q, fen, model.fs), float_eval(model, fen)
        worst = max(worst, abs(qv - fv))
        print(f"check: quantized {qv:6d}  float {fv:8.1f}  {fen}", flush=True)
    if model.fs.v2 or model.fs.v3 or model.fs.v4:
        print(f"check: largest |quantized - float| {worst:.1f} cp over {len(fens)} positions", flush=True)
    return worst


def main_stream(args, dev):
    files = sorted({f for p in args.data for f in glob.glob(p, recursive=True)})
    if not files:
        raise SystemExit(f"no data files match {args.data}")
    maps = [np.memmap(f, dtype=RECORD, mode="r") for f in files]
    n = sum(len(m) for m in maps)
    block = int(max(1024, min(65536, n // 1000)))
    blocks = [(i, s, min(len(m), s + block)) for i, m in enumerate(maps) for s in range(0, len(m), block)]
    rng = np.random.default_rng(1)
    order = rng.permutation(len(blocks))
    n_val_blocks = max(1, min(len(blocks) // 50, -(-200_000 // block)))
    val_blocks = [blocks[i] for i in order[:n_val_blocks]]
    train_blocks = [blocks[i] for i in order[n_val_blocks:]]
    if args.max_positions:
        kept, total = [], 0
        for b in train_blocks:
            if total >= args.max_positions:
                break
            kept.append(b)
            total += b[2] - b[1]
        train_blocks = kept
    n_train = sum(e - s for _, s, e in train_blocks)
    per_chunk = max(1, args.stream // block)

    def load(bl):
        rec = sane(np.concatenate([np.asarray(maps[f][s:e]) for f, s, e in bl]))
        us, them = decode(rec, fs=args.fs)
        if args.fs.v4:
            us_block, them_block = decode_threats(rec, fs=args.fs)
        else:
            us_block, them_block = None, None
        return us, them, us_block, them_block, out_buckets(rec, args.fs), targets(rec, args.wdl)

    def chunks_of(epoch_blocks):
        return [epoch_blocks[i:i + per_chunk] for i in range(0, len(epoch_blocks), per_chunk)]
    def steps_in(chunks):
        return sum(max(1, sum(e - s for _, s, e in c) // args.batch) for c in chunks)

    to = lambda a: None if a is None else torch.from_numpy(np.ascontiguousarray(a)).to(dev)
    sel = lambda a, idx: None if a is None else a[idx]
    vu, vt, vub, vtb, vb, vy = load(val_blocks)
    va = [to(vu), to(vt), to(vub), to(vtb), to(vb), to(vy)]
    n_val = len(vy)
    del vu, vt, vub, vtb, vb
    print(f"streaming {n:,} positions from {len(files)} file(s): {n_train:,} for training, {n_val:,} for validation, "
          f"blocks of {block:,}, chunks of about {per_chunk * block:,}", flush=True)

    model = build_model(args, dev)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    done = 0
    resume_epoch = 1
    resume_chunk = 0
    resume_intra = 0
    plan = None
    if args.resume:
        state = torch.load(args.resume, map_location=dev)
        require_same_shape(state, model, args.resume)
        model.load_state_dict(state)
        side = os.path.splitext(args.resume)[0] + ".train.pt"
        if os.path.exists(side):
            extra = torch.load(side, map_location=dev, weights_only=False)
            if "opt" in extra and len(extra["opt"]["state"]):
                opt.load_state_dict(extra["opt"])
            if "progress" in extra:
                done = int(extra["progress"].get("step", 0))
                resume_epoch = max(1, int(extra["progress"].get("epoch", 1)))
                resume_chunk = max(0, int(extra["progress"].get("chunk", 0)))
                resume_intra = max(0, int(extra["progress"].get("intra", 0)))
                if "rng" in extra:
                    np.random.set_state(extra["rng"]["numpy"])
                    torch.set_rng_state(extra["rng"]["torch"].cpu())
            plan = extra.get("plan")
            if (plan or {}).get("fixed_steps", 0) != args.total_steps:
                raise SystemExit(f"{side} was saved with --total-steps {(plan or {}).get('fixed_steps', 0)}; "
                                 "resume it with the same value")
            print(f"resumed from {args.resume} at step {done:,} epoch {resume_epoch} chunk {resume_chunk} "
                  f"with optimizer state", flush=True)
        else:
            print(f"resumed from {args.resume} (weights only, no optimizer state)", flush=True)

    def loss_on(u, t, ub, tb, b, y):
        return (torch.sigmoid(model(u.long(), t.long(), None if b is None else b.long(),
                                    None if ub is None else ub.long(),
                                    None if tb is None else tb.long())) - y).square().mean()

    epoch_order = lambda e: [train_blocks[i] for i in np.random.default_rng(1000 + e).permutation(len(train_blocks))]
    steps_per_epoch = steps_in(chunks_of(epoch_order(1)))
    workers = max(1, int(args.decode_workers or 1))
    if args.torch_threads:
        torch.set_num_threads(int(args.torch_threads))
        print(f"torch {torch.get_num_threads()} intra-op thread(s), {workers} decode thread(s)", flush=True)
    elif workers > 1:
        print(f"torch {torch.get_num_threads()} intra-op thread(s), {workers} decode thread(s) "
              f"(consider --torch-threads to stop them fighting for cores)", flush=True)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    depth = workers + 1  # chunks in flight: `workers` decoding, one being trained

    def submit_from(chunk_list, start_c):
        return {c: pool.submit(load, chunk_list[c])
                for c in range(start_c, min(start_c + depth, len(chunk_list)))}

    def chunks_at(e):
        return chunks_of(epoch_order(e))

    probe_chunks = chunks_at(resume_epoch)
    probe_at = min(resume_chunk, max(0, len(probe_chunks) - 1))
    prefetch = submit_from(probe_chunks, probe_at) if probe_chunks else {}

    step_limit = None
    if args.total_steps:
        need, epochs = 0, 0
        while need < args.total_steps:
            epochs += 1
            got = steps_in(chunks_at(epochs))
            if not got:
                raise SystemExit("no training positions for --total-steps")
            need += got
        args.epochs = epochs
        step_limit = args.total_steps
        print(f"fixed plan: {args.total_steps:,} steps over {epochs} epoch(s)", flush=True)
    if args.time_budget:
        model.train()
        cu, ct, cub, ctb, cb, cy = prefetch[probe_at].result()
        cut = slice(0, args.batch * 24)
        tr = [to(cu[cut]), to(ct[cut]), to(sel(cub, cut)), to(sel(ctb, cut)), to(sel(cb, cut)), to(cy[cut])]
        n_probe = len(tr[5])  # targets are always present; the block arrays are None for v1/v2
        def seconds_per_step(k, off):
            t0 = time.time()
            for i in range(k):
                j = ((off + i) * args.batch) % max(1, n_probe - args.batch + 1)
                opt.zero_grad(set_to_none=True)
                win = slice(j, j + args.batch)
                loss_on(tr[0][win], tr[1][win], sel(tr[2], win), sel(tr[3], win), sel(tr[4], win),
                        tr[5][win]).backward()
            if dev.type == "cuda":
                torch.cuda.synchronize()
            return (time.time() - t0) / k
        seconds_per_step(3, 0)
        per_step = seconds_per_step(20, 3) * 1.1
        opt.zero_grad(set_to_none=True)
        del tr
        planned = int(args.time_budget * 60 / per_step)
        step_limit = max(1, min(steps_per_epoch * args.epochs, planned))
        full_epochs = step_limit // steps_per_epoch
        args.epochs = max(1, -(-step_limit // steps_per_epoch))
        print(f"time budget {args.time_budget:.0f} min, {per_step * 1000:.0f} ms per step: "
              f"{step_limit:,} steps, {full_epochs} full epoch(s) and {step_limit - full_epochs * steps_per_epoch:,} more",
              flush=True)

    total_steps = step_limit or steps_per_epoch * args.epochs
    if plan and plan.get("total_steps"):
        total_steps = max(int(plan["total_steps"]), done + 1)
        if step_limit is not None:
            step_limit = min(step_limit, total_steps)
    warmup = min(200, max(1, total_steps // 10 + 1))
    start_step = done

    def lr_factor(s):
        g = start_step + s
        return min(1.0, (g + 1) / warmup) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(g, total_steps) / total_steps)))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_factor)
    print(f"training {n_train:,} positions, {args.epochs} epochs x {steps_per_epoch} steps, hidden {args.hidden}, "
          f"plan {total_steps:,} steps from {start_step:,}", flush=True)
    start = time.time()

    def save_atomic(path, obj):
        tmp = path + ".tmp"
        torch.save(obj, tmp)
        os.replace(tmp, path)

    def checkpoint(step, epoch_label, loss_value, chunk, intra, next_epoch):
        base = args.out.rsplit(".", 1)[0]
        save_atomic(base + ".pt", model.state_dict())
        save_atomic(base + ".train.pt", {
            "opt": opt.state_dict(),
            "progress": {"epoch": int(next_epoch), "step": int(step), "chunk": int(chunk), "intra": int(intra),
                         "train_loss": float(loss_value), "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
            "plan": {"total_steps": int(total_steps), "warmup": int(warmup), "epochs": int(args.epochs),
                     "batch": int(args.batch), "lr": float(args.lr), "hidden": int(args.hidden),
                     **({"fixed_steps": int(args.total_steps)} if args.total_steps else {}),
                     **({"input_buckets": args.fs.input_buckets, "output_buckets": args.fs.output_buckets,
                         "mirror": args.fs.mirror} if args.fs.v2 else {})},
            "rng": {"numpy": np.random.get_state(), "torch": torch.get_rng_state()},
        })
        json.dump({"epoch": int(epoch_label), "step": int(step), "train_loss": float(loss_value),
                   "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                  open(base + ".state.json", "w"))

    for epoch in range(resume_epoch, args.epochs + 1):
        model.train()
        chunks = chunks_at(epoch)
        if not chunks:
            break
        start_c = resume_chunk if epoch == resume_epoch else 0
        start_c = min(start_c, len(chunks) - 1)
        pending = prefetch if epoch == resume_epoch else submit_from(chunks, 0)
        running, steps = 0.0, 0
        stop = False
        stop_at = None
        for c in range(start_c, len(chunks)):
            cu, ct, cub, ctb, cb, cy = pending.pop(c).result()
            nxt = c + depth
            if nxt < len(chunks):
                pending[nxt] = pool.submit(load, chunks[nxt])
            tr = [to(cu), to(ct), to(cub), to(ctb), to(cb), to(cy)]
            del cu, ct, cub, ctb, cb, cy
            m = len(tr[5])
            gen = torch.Generator(device=dev).manual_seed(1_000_000 + epoch * 10_000 + c)
            perm = torch.randperm(m, device=dev, generator=gen)
            first_i = resume_intra if (epoch == resume_epoch and c == resume_chunk) else 0
            for i in range(first_i, max(1, m // args.batch)):
                if args.stop_after and done >= args.stop_after:
                    stop = True
                    stop_at = (c, i)
                    break
                if step_limit is not None and done >= step_limit:
                    stop = True
                    stop_at = (c, i)
                    break
                if args.time_budget and time.time() - start >= args.time_budget * 60:
                    stop = True
                    stop_at = (c, i)
                    break
                idx = perm[i * args.batch:(i + 1) * args.batch]
                loss = loss_on(tr[0][idx], tr[1][idx], sel(tr[2], idx), sel(tr[3], idx), sel(tr[4], idx), tr[5][idx])
                opt.zero_grad(set_to_none=True)
                loss.backward()
                opt.step()
                model.clip()
                sched.step()
                running += loss.item()
                steps += 1
                done += 1
                if done in args.snapshot_steps:
                    save_atomic(f"{args.out.rsplit('.', 1)[0]}.s{done}.pt", model.state_dict())
                    print(f"snapshot step {done:,}", flush=True)
                if args.save_steps and done % args.save_steps == 0:
                    checkpoint(done, epoch, running / max(1, steps), c, i + 1, epoch)
                    print(f"checkpoint step {done:,} at {time.time() - start:.0f}s", flush=True)
            del tr, perm
            if stop:
                break
        model.eval()
        with torch.no_grad():
            val = sum(loss_on(va[0][j:j + 65536], va[1][j:j + 65536],
                              sel(va[2], slice(j, j + 65536)), sel(va[3], slice(j, j + 65536)),
                              sel(va[4], slice(j, j + 65536)), va[5][j:j + 65536]).item() * len(va[5][j:j + 65536])
                      for j in range(0, n_val, 65536)) / n_val
        print(f"epoch {epoch:3d}  train {running / max(1, steps):.5f}  val {val:.5f}  lr {sched.get_last_lr()[0]:.2e}  "
              f"{time.time() - start:.0f}s", flush=True)
        export(model, args.out)
        if stop_at is not None:
            checkpoint(done, epoch, running / max(1, steps), stop_at[0], stop_at[1], epoch)
        else:
            checkpoint(done, epoch, running / max(1, steps), 0, 0, epoch + 1)
        if stop:
            print(f"training stopped after {done:,} steps", flush=True)
            break
    pool.shutdown()
    if args.total_steps and done < args.total_steps and not args.stop_after:
        raise SystemExit(f"training ended after {done:,} of the {args.total_steps:,} planned steps")
    self_check(model, quantize(model))


def build_model(args, dev):
    model = NNUE(args.hidden, args.fs)
    if args.init_from:
        how = warm_start(model, torch.load(args.init_from, map_location="cpu"), args.init_flip)
        print(f"warm start from {args.init_from}: {how}", flush=True)
    return model.to(dev)


def step_list(text):
    steps = sorted({int(s) for s in text.split(",") if s.strip()})
    if any(s <= 0 for s in steps):
        raise ValueError(text)
    return steps


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data", nargs="+", required=True, help="glob(s) of datagen .bin files")
    p.add_argument("--out", default="nexarch.nnue")
    p.add_argument("--hidden", type=int, default=128)
    p.add_argument("--epochs", type=int, default=20)
    p.add_argument("--batch", type=int, default=16384)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--wdl", type=float, default=0.5, help="weight of the game result vs the search score")
    p.add_argument("--max-positions", type=int, default=0)
    p.add_argument("--resume", help="continue from a .pt checkpoint")
    p.add_argument("--device", default="auto")
    p.add_argument("--time-budget", type=float, default=0,
                   help="minutes: train fewer epochs if --epochs would not fit (timed on the first steps)")
    p.add_argument("--save-steps", type=int, default=4000,
                   help="write a checkpoint every N steps so a killed job loses at most that much")
    p.add_argument("--stop-after", type=int, default=0, metavar="N",
                   help="stop after N total steps without changing the LR plan (used by the recovery test)")
    p.add_argument("--stream", type=int, default=0, metavar="N",
                   help="train from disk in shuffled chunks of about N positions (for data that does not fit in memory)")
    p.add_argument("--decode-workers", type=int, default=1, metavar="N",
                   help="threads that decode and pack chunks while the GPU trains (--stream only; numpy releases the "
                        "GIL for this work, so 4 threads decode about 3.6x faster than one). Memory is "
                        "N+1 chunks at once, so shrink --stream when raising this")
    p.add_argument("--torch-threads", type=int, default=0, metavar="N",
                   help="torch intra-op threads (0 = leave the default). Set this to 1-2 when --decode-workers is "
                        "close to the CPU count, otherwise compute and decoding fight for the same cores")
    p.add_argument("--total-steps", type=int, default=0, metavar="N",
                   help="train exactly N steps: the LR schedule spans N steps and training stops at N, whatever the "
                        "data size or --epochs (--stream only; not with --time-budget)")
    p.add_argument("--snapshot-steps", type=step_list, default="", metavar="A,B,...",
                   help="also keep the weights at these steps as OUT.sSTEP.pt, separate from the rolling checkpoint "
                        "(--stream only)")
    p.add_argument("--input-buckets", type=int, default=1, choices=[1, 16],
                   help="king buckets of the input layer: 1 (768 inputs) or 16 (12,288 inputs, docs/nnue-v2.md)")
    p.add_argument("--mirror", action="store_true",
                   help="mirror each side's features left-right when its king is on files e-h")
    p.add_argument("--output-buckets", type=int, default=1, choices=[1, 8],
                   help="output layers selected by the piece count: 1 or 8")
    p.add_argument("--init-from", metavar="PT",
                   help="start from this checkpoint with a fresh optimizer and schedule: a v1 checkpoint of the same "
                        "hidden size is copied into every input and output bucket (warm start)")
    p.add_argument("--init-flip", action="store_true",
                   help="with --mirror and a v1 --init-from: copy the v1 weights mirrored left-right, so the warm "
                        "start equals v1 for sides whose king is on files e-h instead of a-d")
    p.add_argument("--block", default="none", choices=["none", "pawn-pairs", "threats"],
                   help="sparse feature branch: none (v1/v2), pawn-pairs (v3, docs/nnue-v3.md) or threats (v4)")
    p.add_argument("--block-hidden", type=int, default=0,
                   help="width of the sparse branch (0 = the engine default for the kind: 16 for pawn-pairs, "
                        "32 for threats)")
    args = p.parse_args()
    if args.block == "none":
        block_kind, block_inputs = FeatureSet.BLOCK_NONE, 0
    elif args.block == "pawn-pairs":
        block_kind, block_inputs = FeatureSet.BLOCK_PAWN_PAIRS, 1536
    else:
        block_kind, block_inputs = FeatureSet.BLOCK_THREATS, THREAT_INPUTS
    if args.block != "none" and not args.block_hidden:
        args.block_hidden = 16 if args.block == "pawn-pairs" else 32
    if args.block == "none":
        args.block_hidden = 0
    args.fs = FeatureSet(args.input_buckets, args.output_buckets, args.mirror,
                         block_kind=block_kind, block_inputs=block_inputs, block_hidden=args.block_hidden)
    if args.fs.v3:
        p.error("--block pawn-pairs has no trainer decoder (the v3 pilot was skipped); use --block threats")
    if args.init_from and args.resume:
        p.error("--init-from and --resume cannot be combined")
    if args.init_flip and not (args.mirror and args.init_from):
        p.error("--init-flip needs --mirror and --init-from")
    if args.total_steps < 0:
        p.error("--total-steps must not be negative")
    if args.total_steps and args.time_budget:
        p.error("--total-steps and --time-budget cannot be combined")
    if (args.total_steps or args.snapshot_steps) and not args.stream:
        p.error("--total-steps and --snapshot-steps need --stream")
    if args.total_steps and args.snapshot_steps and args.snapshot_steps[-1] > args.total_steps:
        p.error("--snapshot-steps must not exceed --total-steps")

    torch.manual_seed(0)
    dev = torch.device("cuda" if args.device == "auto" and torch.cuda.is_available() else
                       args.device if args.device != "auto" else "cpu")
    print(f"device: {dev}" + (f" ({torch.cuda.get_device_name(dev)})" if dev.type == "cuda" else ""), flush=True)
    if args.stream:
        return main_stream(args, dev)

    rec = load_records(args.data, args.max_positions)
    t0 = time.time()
    us, them = decode(rec, fs=args.fs)
    bk = out_buckets(rec, args.fs)
    tgt = targets(rec, args.wdl)
    print(f"decoded in {time.time() - t0:.1f}s; mean target {tgt.mean():.3f}", flush=True)

    n = len(rec)
    order = np.random.default_rng(1).permutation(n)
    n_val = min(max(n // 50, 1), 200_000)
    val_idx, train_idx = order[:n_val], order[n_val:]
    to = lambda a: None if a is None else torch.from_numpy(np.ascontiguousarray(a)).to(dev)
    sel = lambda a, idx: None if a is None else a[idx]
    tr = [to(us[train_idx]), to(them[train_idx]), to(sel(bk, train_idx)), to(tgt[train_idx])]
    if args.fs.block_kind != FeatureSet.BLOCK_NONE:
        us_thr, them_thr = decode_threats(rec[train_idx], fs=args.fs)
        tr.extend([to(us_thr), to(them_thr)])
    else:
        tr.extend([None, None])
    va = [to(us[val_idx]), to(them[val_idx]), to(sel(bk, val_idx)), to(tgt[val_idx])]
    if args.fs.block_kind != FeatureSet.BLOCK_NONE:
        us_thr_v, them_thr_v = decode_threats(rec[val_idx], fs=args.fs)
        va.extend([to(us_thr_v), to(them_thr_v)])
    else:
        va.extend([None, None])
    del us, them, bk, tgt

    model = build_model(args, dev)
    if args.resume:
        state = torch.load(args.resume, map_location=dev)
        require_same_shape(state, model, args.resume)
        model.load_state_dict(state)
        print(f"resumed from {args.resume}", flush=True)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.0)
    steps_per_epoch = max(1, math.ceil(len(train_idx) / args.batch))

    def loss_on(u, t, ub, tb, b, y):
        return (torch.sigmoid(model(u.long(), t.long(), None if b is None else b.long(),
                                    None if ub is None else ub.long(),
                                    None if tb is None else tb.long())) - y).square().mean()

    step_limit = None
    if args.time_budget:
        model.train()
        probe = torch.randperm(len(train_idx), device=dev)

        def seconds_per_step(k):
            t = time.time()
            for i in range(k):
                idx = probe[(i * args.batch) % len(train_idx):][:args.batch]
                opt.zero_grad(set_to_none=True)
                loss_on(tr[0][idx], tr[1][idx], tr[4][idx], tr[5][idx], sel(tr[2], idx), tr[3][idx]).backward()
            if dev.type == "cuda":
                torch.cuda.synchronize()
            return (time.time() - t) / k

        seconds_per_step(3)
        per_step = seconds_per_step(20) * 1.1
        opt.zero_grad(set_to_none=True)
        del probe
        planned = int(args.time_budget * 60 / per_step)
        step_limit = max(1, min(steps_per_epoch * args.epochs, planned))
        full_epochs = step_limit // steps_per_epoch
        args.epochs = max(1, -(-step_limit // steps_per_epoch))
        print(f"time budget {args.time_budget:.0f} min, {per_step * 1000:.0f} ms per step: "
              f"{step_limit:,} steps, {full_epochs} full epoch(s) and {step_limit - full_epochs * steps_per_epoch:,} more",
              flush=True)

    total_steps = step_limit or steps_per_epoch * args.epochs
    warmup = min(200, total_steps // 10 + 1)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / warmup) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(s, total_steps) / total_steps))))

    print(f"training {len(train_idx):,} positions, {args.epochs} epochs x {steps_per_epoch} steps, hidden {args.hidden}", flush=True)
    start = time.time()
    done = 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(len(train_idx), device=dev)
        running = 0.0
        stop = False
        for i in range(steps_per_epoch):
            if step_limit is not None and done >= step_limit:
                stop = True
                break
            if args.time_budget and time.time() - start >= args.time_budget * 60:
                stop = True
                break
            idx = perm[i * args.batch:(i + 1) * args.batch]
            loss = loss_on(tr[0][idx], tr[1][idx], tr[4][idx], tr[5][idx], sel(tr[2], idx), tr[3][idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            model.clip()
            sched.step()
            running += loss.item()
            done += 1
        model.eval()
        with torch.no_grad():
            val = sum(loss_on(va[0][j:j + 65536], va[1][j:j + 65536], va[4][j:j + 65536], va[5][j:j + 65536],
                              sel(va[2], slice(j, j + 65536)), va[3][j:j + 65536]).item() * len(va[3][j:j + 65536])
                      for j in range(0, n_val, 65536)) / n_val
        print(f"epoch {epoch:3d}  train {running / max(1, done - (epoch - 1) * steps_per_epoch):.5f}  val {val:.5f}  lr {sched.get_last_lr()[0]:.2e}  "
              f"{time.time() - start:.0f}s", flush=True)
        if stop:
            print(f"time budget reached after {done:,} steps", flush=True)
            break

    export(model, args.out)
    torch.save(model.state_dict(), args.out.rsplit(".", 1)[0] + ".pt")
    self_check(model, quantize(model))


if __name__ == "__main__":
    main()

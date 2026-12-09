#!/usr/bin/env python3
"""Builds an on-distribution validation set: positions from Nexarch's own games, scored by Stockfish 19.

The frozen eval set is a sample of the training sources (T80, Lichess, fishnet, graded self-play). This
set instead samples positions the engine actually reaches in its 10+0.1 and fixed-limit games, keeps
quiet ones (side to move not in check, the move played next is not a capture or promotion), removes
duplicates, and labels each with Stockfish 19's expected score from its WDL output at a fixed node
count. Positions are stored in the trainer's 32-byte record format so the same decoder can score them.

    make_ondist.py --pgn a.pgn --pgn b.pgn --n 25000 --nodes 50000 --out ondist
writes ondist.bin (records) and ondist.npz (Stockfish labels and metadata).
"""
import argparse
import random

import chess
import chess.engine
import chess.pgn
import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
RESULT = {"1-0": 2, "1/2-1/2": 1, "0-1": 0}


def candidates(paths, min_ply):
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            while True:
                game = chess.pgn.read_game(fh)
                if game is None:
                    break
                res = RESULT.get(game.headers.get("Result", "*"))
                if res is None:
                    continue
                board = game.board()
                moves = list(game.mainline_moves())
                for ply, mv in enumerate(moves):
                    if ply >= min_ply and not board.is_check() and not board.is_capture(mv) and mv.promotion is None:
                        out.append((board.fen(), res, path))
                    board.push(mv)
    return out


def encode(board, score_white, result_white):
    r = np.zeros(1, RECORD)[0]
    occ = 0
    codes = []
    for sq in range(64):
        p = board.piece_at(sq)
        if p is None:
            continue
        occ |= 1 << sq
        codes.append((0 if p.color == chess.WHITE else 1) * 6 + p.piece_type - 1)
    pcs = np.zeros(16, np.uint8)
    for i, c in enumerate(codes):
        pcs[i // 2] |= c << (4 * (i % 2))
    r["occ"] = occ
    r["pcs"] = pcs
    r["score"] = int(max(-32000, min(32000, score_white)))
    r["result"] = result_white
    r["stm"] = 0 if board.turn == chess.WHITE else 1
    r["fullmove"] = board.fullmove_number
    r["halfmove"] = min(board.halfmove_clock, 255)
    r["spare"] = 0
    return r


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pgn", action="append", required=True)
    ap.add_argument("--n", type=int, default=25000)
    ap.add_argument("--nodes", type=int, default=50000)
    ap.add_argument("--min-ply", type=int, default=4, help="skip the first plies after the book position")
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--stockfish", default="/home/mark/projects/nexarch/engines/bin/stockfish")
    ap.add_argument("--evalfile", default="/home/mark/projects/nexarch/engines/bin/nn-1a298aa575a0.nnue")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    pool = candidates(args.pgn, args.min_ply)
    seen, unique = set(), []
    for fen, res, src in pool:
        key = " ".join(fen.split()[:4])
        if key not in seen:
            seen.add(key)
            unique.append((fen, res, src))
    random.Random(args.seed).shuffle(unique)
    picked = unique[: args.n]
    print(f"{len(pool):,} quiet positions, {len(unique):,} unique, labelling {len(picked):,} at {args.nodes:,} nodes",
          flush=True)

    eng = chess.engine.SimpleEngine.popen_uci(["nice", "-n", "19", args.stockfish])
    eng.configure({"Threads": 1, "Hash": 16, "EvalFile": args.evalfile, "UCI_ShowWDL": True})
    recs = np.zeros(len(picked), RECORD)
    sf_cp = np.zeros(len(picked), np.int32)
    sf_e = np.zeros(len(picked), np.float64)
    mate = np.zeros(len(picked), bool)
    srcs = []
    try:
        for i, (fen, res, src) in enumerate(picked):
            board = chess.Board(fen)
            info = eng.analyse(board, chess.engine.Limit(nodes=args.nodes))
            pov = info["score"].pov(board.turn)
            mate[i] = pov.is_mate()
            sf_cp[i] = pov.score(mate_score=32000)
            w = info["wdl"].pov(board.turn)
            sf_e[i] = (w.wins + 0.5 * w.draws) / max(1, w.total())
            white_cp = sf_cp[i] if board.turn == chess.WHITE else -sf_cp[i]
            recs[i] = encode(board, white_cp, res)
            srcs.append(src)
            if (i + 1) % 1000 == 0:
                print(f"labelled {i + 1:,}", flush=True)
    finally:
        eng.quit()
    recs.tofile(args.out + ".bin")
    np.savez(args.out + ".npz", sf_cp=sf_cp, sf_e=sf_e, mate=mate, src=np.array(srcs),
             fen=np.array([p[0] for p in picked]), nodes=args.nodes, seed=args.seed)
    print(f"wrote {args.out}.bin and {args.out}.npz ({len(recs):,} positions)", flush=True)


if __name__ == "__main__":
    main()

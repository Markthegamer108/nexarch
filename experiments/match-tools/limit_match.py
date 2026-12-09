#!/usr/bin/env python3
"""Paired fixed-node or fixed-depth diagnostic match (temporary tool, not part of a repo).

Same pairing/adjudication rules as nexarch/experiments/match/sprt_match.py, but the
per-move limit is a node count or a depth instead of a clock. This separates evaluation
quality from time-management and nps effects.

  python limit_match.py --base SF --cand NEX --nodes 50000 --max-pairs 100 ...
"""
import argparse
import json
import math
import os
import platform
import random
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, "/home/mark/projects/nexarch/experiments/match")
import sprt_stats  # noqa: E402


def llr(scores, elo0, elo1):
    return sprt_stats.llr(scores, elo0, elo1, "approx")


def elo_estimate(pair_scores):
    n = len(pair_scores)
    mu = sum(pair_scores) / n
    var = sum((x - mu) ** 2 for x in pair_scores) / n
    se = math.sqrt(var / n) if n > 1 else 0.5
    f = lambda s: -400 * math.log10(1 / min(max(s, 1e-6), 1 - 1e-6) - 1)
    return f(mu), f(mu - 1.96 * se), f(mu + 1.96 * se)


def parse_opt(items):
    out = {}
    for o in items:
        k, v = o.split("=", 1)
        out[k] = int(v) if v.lstrip("-").isdigit() else v
    return out


class Player:
    def __init__(self, name, path, opts):
        self.name, self.path, self.opts = name, path, opts

    def open(self):
        eng = chess.engine.SimpleEngine.popen_uci(["nice", "-n", "10", self.path])
        eng.configure(self.opts)
        return eng


def play_game(white, black, ew, eb, fen, limit, max_plies, round_tag):
    start = chess.Board(fen)
    board = start.copy()
    engines = {chess.WHITE: ew, chess.BLACK: eb}
    names = {chess.WHITE: white.name, chess.BLACK: black.name}
    lose = lambda side: ("0-1" if side == chess.WHITE else "1-0")
    result, reason = None, None
    hist = {chess.WHITE: [], chess.BLACK: []}
    stats = {white.name: [], black.name: []}
    comments = []
    while True:
        outcome = board.outcome(claim_draw=True)
        if outcome:
            result, reason = outcome.result(), outcome.termination.name.lower()
            break
        if board.ply() >= max_plies:
            result, reason = "1/2-1/2", "max plies"
            break
        stm = board.turn
        t0 = time.monotonic()
        try:
            res = engines[stm].play(board, limit, info=chess.engine.INFO_BASIC | chess.engine.INFO_SCORE)
        except chess.engine.EngineError as e:
            result, reason = lose(stm), f"engine error {names[stm]}: {e}"
            break
        used_ms = int((time.monotonic() - t0) * 1000)
        stats[names[stm]].append((used_ms, res.info.get("depth", 0), res.info.get("nodes", 0)))
        comments.append(f"{used_ms}ms d{res.info.get('depth', '?')} n{res.info.get('nodes', '?')} "
                        f"{res.info['score'].pov(stm) if 'score' in res.info else '?'}")
        if res.move is None or res.move not in board.legal_moves:
            result, reason = lose(stm), f"illegal move {names[stm]}"
            break
        score = res.info.get("score")
        board.push(res.move)
        hist[stm].append(score.white().score(mate_score=100000) if score is not None else None)
        w, b = hist[chess.WHITE][-4:], hist[chess.BLACK][-4:]
        if len(w) == 4 and len(b) == 4 and None not in w + b:
            if all(x >= 1000 for x in w + b):
                result, reason = "1-0", "adjudication: both engines agree white wins"
                break
            if all(x <= -1000 for x in w + b):
                result, reason = "0-1", "adjudication: both engines agree black wins"
                break
        w, b = hist[chess.WHITE][-10:], hist[chess.BLACK][-10:]
        if board.ply() >= 80 and len(w) == 10 and len(b) == 10 and None not in w + b and all(abs(x) <= 8 for x in w + b):
            result, reason = "1/2-1/2", "adjudication: draw"
            break
    pgn = chess.pgn.Game()
    pgn.setup(start)
    node = pgn
    for k, mv in enumerate(board.move_stack):
        node = node.add_variation(mv)
        if k < len(comments):
            node.comment = comments[k]
    pgn.headers.update({"Event": "nexarch limit", "Round": round_tag, "White": white.name, "Black": black.name,
                        "Result": result, "Termination": reason, "TimeControl": "nodes"})
    return result, reason, str(pgn), stats


def merge_stats(*games):
    out = {}
    for st in games:
        for name, moves in st.items():
            o = out.setdefault(name, {"moves": 0, "ms": 0, "depth": 0, "nodes": 0})
            o["moves"] += len(moves)
            o["ms"] += sum(m[0] for m in moves)
            o["depth"] += sum(m[1] for m in moves)
            o["nodes"] += sum(m[2] for m in moves)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True)
    ap.add_argument("--base-opt", action="append", default=[])
    ap.add_argument("--cand", required=True)
    ap.add_argument("--cand-opt", action="append", default=[])
    ap.add_argument("--net", default="/home/mark/projects/nexarch/nets/nexarch-g4.nnue")
    ap.add_argument("--book", default="/home/mark/projects/trident/openings/uho-8mvs.epd")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--nodes", type=int)
    group.add_argument("--depth", type=int)
    ap.add_argument("--max-pairs", type=int, default=100)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--max-plies", type=int, default=400)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    common = {"Threads": 1, "Hash": 16, "EvalFile": args.net}
    base = Player("base", args.base, {**common, **parse_opt(args.base_opt)})
    cand = Player("cand", args.cand, {**common, **parse_opt(args.cand_opt)})
    limit = chess.engine.Limit(nodes=args.nodes) if args.nodes else chess.engine.Limit(depth=args.depth)

    sha = lambda p: subprocess.run(["sha256sum", p], capture_output=True, text=True).stdout.split()[0]
    config = {"base": args.base, "base_sha256": sha(args.base), "base_opts": base.opts,
              "cand": args.cand, "cand_sha256": sha(args.cand), "cand_opts": cand.opts,
              "net_sha256": sha(args.net), "book": args.book, "book_sha256": sha(args.book),
              "nodes": args.nodes, "depth": args.depth, "seed": args.seed, "concurrency": args.concurrency,
              "max_pairs": args.max_pairs, "host": platform.node(), "cpus": os.cpu_count()}
    (out / "config.json").write_text(json.dumps(config, indent=2))

    fens = [" ".join(l.split()[:4]) + " 0 1" for l in Path(args.book).read_text().splitlines() if l.strip()]
    random.Random(args.seed).shuffle(fens)
    lock = threading.Lock()
    scores = []
    done = 0

    def run_pair(idx):
        nonlocal done
        fen = fens[idx % len(fens)]
        eb, ec = base.open(), cand.open()
        try:
            r1, why1, pgn1, st1 = play_game(cand, base, ec, eb, fen, limit, args.max_plies, f"{idx}.1")
            r2, why2, pgn2, st2 = play_game(base, cand, eb, ec, fen, limit, args.max_plies, f"{idx}.2")
        finally:
            eb.quit()
            ec.quit()
        val = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
        s = (val[r1] + (1 - val[r2])) / 2
        with lock:
            with open(out / "games.pgn", "a") as f:
                f.write(pgn1 + "\n\n" + pgn2 + "\n\n")
            rec = {"pair": idx, "fen": fen, "g1": [r1, why1], "g2": [r2, why2], "cand_pair_score": s,
                   "stats": merge_stats(st1, st2)}
            with open(out / "pairs.jsonl", "a") as f:
                f.write(json.dumps(rec) + "\n")
            scores.append(s)
            done += 1
            if done % 10 == 0:
                e, el, eh = elo_estimate(scores)
                penta = [sum(1 for x in scores if x == k / 4) for k in range(5)]
                print(f"pairs {done}  penta {penta}  elo {e:+.1f} ({el:+.1f}..{eh:+.1f})", flush=True)

    with ThreadPoolExecutor(args.concurrency) as ex:
        list(ex.map(run_pair, range(args.max_pairs)))

    e, el, eh = elo_estimate(scores) if scores else (0, 0, 0)
    penta = [sum(1 for x in scores if x == k / 4) for k in range(5)]
    summary = {"pairs": len(scores), "games": 2 * len(scores), "pentanomial": penta, "elo": e, "elo_95": [el, eh],
               "nodes": args.nodes, "depth": args.depth,
               "per_engine": {}}
    totals = {}
    for line in (out / "pairs.jsonl").read_text().splitlines():
        rec = json.loads(line)
        for name, o in rec["stats"].items():
            t = totals.setdefault(name, {"moves": 0, "ms": 0, "depth": 0, "nodes": 0})
            for f in t:
                t[f] += o[f]
    summary["per_engine"] = {n: {"moves": t["moves"], "mean_ms_per_move": t["ms"] / max(t["moves"], 1),
                                 "mean_depth": t["depth"] / max(t["moves"], 1),
                                 "mean_nodes": t["nodes"] / max(t["moves"], 1)} for n, t in totals.items()}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

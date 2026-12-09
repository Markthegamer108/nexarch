#!/usr/bin/env python3
"""SPSA tuning of Trident's search constants (the T_* options of a -DTRIDENT_TUNE build).

Every iteration perturbs all parameters at once by +-c_k (random signs), plays one game pair (same opening,
colours swapped) between the "plus" and the "minus" engine at a fixed node count, and moves each parameter
by R_k * c_k * result * sign, where result is (plus points - minus points) over the pair. The schedule
follows the usual SPSA settings (alpha 0.602, gamma 0.101, A = 10% of the iterations): each parameter has an
end perturbation c_end and an end learning rate r_end, so a_end = r_end * c_end^2.

Parameters, defaults and bounds are read from the engine's own "uci" output, so this file needs no
parameter list. c_end defaults to 1/20 of each parameter's range (at least 1, because they are integers).

The state (theta as floats, iteration count, settings) is written after every pair, so a run can be
stopped and resumed with the same --out directory.

    spsa.py --engine engine/trident-tune --net nets/trident-g5.nnue --book openings/uho-8mvs.epd \
            --nodes 50000 --pairs 10000 --workers 8 --out experiments/spsa/run1
"""
import argparse
import json
import math
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.engine

ALPHA, GAMMA = 0.602, 0.101


def read_params(engine_path):
    eng = chess.engine.SimpleEngine.popen_uci([engine_path])
    params = {}
    for name, opt in eng.options.items():
        if name.startswith("T_") and opt.type == "spin":
            params[name] = {"default": opt.default, "min": opt.min, "max": opt.max}
    eng.quit()
    if not params:
        raise SystemExit(f"{engine_path} has no T_* options: build it with -DTRIDENT_TUNE")
    return params


def load_book(path):
    fens = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 4:
                fen = " ".join(parts[:4])
                fens.append(fen + " 0 1")
    return fens


def play_game(white, black, fen, nodes, max_plies=300):
    """Returns the result for White (1, 0.5, 0) with the same adjudication as the match harnesses."""
    board = chess.Board(fen)
    engines = {chess.WHITE: white, chess.BLACK: black}
    hist = {chess.WHITE: [], chess.BLACK: []}
    game = object()
    while True:
        outcome = board.outcome(claim_draw=True)
        if outcome:
            return {"1-0": 1.0, "0-1": 0.0}.get(outcome.result(), 0.5)
        if board.ply() >= max_plies:
            return 0.5
        stm = board.turn
        res = engines[stm].play(board, chess.engine.Limit(nodes=nodes), game=game, info=chess.engine.INFO_SCORE)
        if res.move is None or res.move not in board.legal_moves:
            return 0.0 if stm == chess.WHITE else 1.0
        score = res.info.get("score")
        board.push(res.move)
        hist[stm].append(score.white().score(mate_score=100000) if score is not None else None)
        w, b = hist[chess.WHITE][-4:], hist[chess.BLACK][-4:]
        if len(w) == 4 and len(b) == 4 and None not in w + b:
            if all(x >= 1000 for x in w + b):
                return 1.0
            if all(x <= -1000 for x in w + b):
                return 0.0
        w, b = hist[chess.WHITE][-10:], hist[chess.BLACK][-10:]
        if board.ply() >= 80 and len(w) == 10 and len(b) == 10 and None not in w + b and all(abs(x) <= 8 for x in w + b):
            return 0.5


class Spsa:
    def __init__(self, args, params):
        self.args = args
        self.lock = threading.Lock()
        self.path = Path(args.out) / "state.json"
        n = args.pairs
        self.A = 0.1 * n
        if self.path.exists():
            st = json.loads(self.path.read_text())
            self.params, self.theta, self.k = st["params"], st["theta"], st["k"]
            print(f"resumed at iteration {self.k}", flush=True)
        else:
            self.params = params
            for p in self.params.values():
                p["c_end"] = max(1.0, (p["max"] - p["min"]) / args.c_divisor)
                p["r_end"] = args.r_end
                p["c"] = p["c_end"] * n ** GAMMA
                p["a"] = p["r_end"] * p["c_end"] ** 2 * (self.A + n) ** ALPHA
            self.theta = {name: float(p["default"]) for name, p in self.params.items()}
            self.k = 0
        self.issued = self.k
        self.log = open(Path(args.out) / "log.jsonl", "a", encoding="utf-8")

    def next_job(self, rng):
        with self.lock:
            if self.issued >= self.args.pairs:
                return None
            k = self.issued
            self.issued += 1
            plus, minus, flips, cks = {}, {}, {}, {}
            for name, p in self.params.items():
                ck = p["c"] / (k + 1) ** GAMMA
                flip = rng.choice((-1, 1))
                t = self.theta[name]
                plus[name] = int(round(min(max(t + ck * flip, p["min"]), p["max"])))
                minus[name] = int(round(min(max(t - ck * flip, p["min"]), p["max"])))
                flips[name], cks[name] = flip, ck
            return k, plus, minus, flips, cks

    def update(self, k, result, flips, cks):
        with self.lock:
            for name, p in self.params.items():
                ak = p["a"] / (self.A + k + 1) ** ALPHA
                rk = ak / cks[name] ** 2
                t = self.theta[name] + rk * cks[name] * result * flips[name]
                self.theta[name] = min(max(t, p["min"]), p["max"])
            self.k += 1
            self.log.write(json.dumps({"k": k, "result": result, "t": time.time()}) + "\n")
            self.log.flush()
            if self.k % 10 == 0 or self.k >= self.args.pairs:
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"params": self.params, "theta": self.theta, "k": self.k,
                                           "settings": vars(self.args)}, indent=1))
                tmp.replace(self.path)
            if self.k % 100 == 0:
                summary = " ".join(f"{n[2:]}={v:.1f}" for n, v in self.theta.items())
                print(f"[{self.k}/{self.args.pairs}] {summary}", flush=True)


def worker(spsa, args, fens, wid):
    rng = random.Random(args.seed * 1000 + wid)
    base = {"Threads": 1, "Hash": 16, "EvalFile": args.net, "Gambits": False}
    a = chess.engine.SimpleEngine.popen_uci(["nice", "-n", "10", args.engine])
    b = chess.engine.SimpleEngine.popen_uci(["nice", "-n", "10", args.engine])
    try:
        while True:
            job = spsa.next_job(rng)
            if job is None:
                return
            k, plus, minus, flips, cks = job
            a.configure({**base, **plus})
            b.configure({**base, **minus})
            fen = rng.choice(fens)
            r1 = play_game(a, b, fen, args.nodes)          # plus as White
            r2 = 1.0 - play_game(b, a, fen, args.nodes)    # plus as Black
            plus_points = r1 + r2
            spsa.update(k, plus_points - (2.0 - plus_points), flips, cks)
    finally:
        a.quit()
        b.quit()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine", required=True)
    ap.add_argument("--net", required=True)
    ap.add_argument("--book", required=True)
    ap.add_argument("--nodes", type=int, default=50000)
    ap.add_argument("--pairs", type=int, default=10000)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--c-divisor", type=float, default=20.0, help="c_end = parameter range / this")
    ap.add_argument("--r-end", type=float, default=0.002)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    Path(args.out).mkdir(parents=True, exist_ok=True)
    params = read_params(args.engine)
    fens = load_book(args.book)
    spsa = Spsa(args, params)
    print(f"{len(spsa.params)} parameters, {len(fens)} openings, {args.pairs} pairs at {args.nodes} nodes, "
          f"{args.workers} workers", flush=True)
    with ThreadPoolExecutor(args.workers) as ex:
        for fu in [ex.submit(worker, spsa, args, fens, w) for w in range(args.workers)]:
            fu.result()
    print(json.dumps({n: round(v) for n, v in spsa.theta.items()}, indent=1), flush=True)


if __name__ == "__main__":
    main()

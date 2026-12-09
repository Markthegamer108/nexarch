#!/usr/bin/env python3
"""Paired engine match with a pentanomial GSPRT, for comparing two Nexarch builds/configs.

* Each opening from the book is played twice with colours reversed (one "pair").
* Openings are drawn without replacement using --seed, so A/B tests see identical openings.
* Clock time control (base + increment), tracked by this script; flag-fall loses.
* Every game goes to <out>/games.pgn; every finished pair to <out>/pairs.jsonl.
  Re-running with the same --out resumes: finished pairs are reloaded, not replayed.
* Stops when the GSPRT log-likelihood ratio crosses a bound, or at --max-pairs.

Hypotheses are in logistic Elo: H0: elo = elo0, H1: elo = elo1 (candidate minus baseline).
The LLR uses the normal approximation on pair scores (as in fishtest's pentanomial GSPRT).
"""
import argparse
import json
import math
import os
import platform
import random
import subprocess
import threading
import time
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.engine
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sprt_stats  # noqa: E402


def expected(elo):
    return 1 / (1 + 10 ** (-elo / 400))


def llr(pair_scores, elo0, elo1, method="approx"):
    """Pentanomial LLR; see sprt_stats.py. 'approx' (normal approximation) is the historical default."""
    return sprt_stats.llr(pair_scores, elo0, elo1, method)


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


def play_game(white, black, ew, eb, fen, tc_ms, inc_ms, max_plies, round_tag, reset_every=0):
    start = chess.Board(fen)
    board = start.copy()
    clock = {chess.WHITE: tc_ms, chess.BLACK: tc_ms}
    made = {chess.WHITE: 0, chess.BLACK: 0}  # moves each side has made, for 40/15-style resets
    engines = {chess.WHITE: ew, chess.BLACK: eb}
    names = {chess.WHITE: white.name, chess.BLACK: black.name}
    lose = lambda side: ("0-1" if side == chess.WHITE else "1-0")
    game = object()
    result, reason = None, None
    hist = {chess.WHITE: [], chess.BLACK: []}  # white-POV centipawns reported by each side
    stats = {white.name: [], black.name: []}  # per move: (ms used, depth, nodes)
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
        limit = chess.engine.Limit(white_clock=clock[chess.WHITE] / 1000, black_clock=clock[chess.BLACK] / 1000,
                                   white_inc=inc_ms / 1000, black_inc=inc_ms / 1000)
        t0 = time.monotonic()
        try:
            res = engines[stm].play(board, limit, game=game, info=chess.engine.INFO_BASIC | chess.engine.INFO_SCORE)
        except chess.engine.EngineError as e:
            result, reason = lose(stm), f"engine error {names[stm]}: {e}"
            break
        used_ms = int((time.monotonic() - t0) * 1000)
        clock[stm] -= used_ms
        stats[names[stm]].append((used_ms, res.info.get("depth", 0), res.info.get("nodes", 0)))
        comments.append(f"{used_ms}ms d{res.info.get('depth', '?')} n{res.info.get('nodes', '?')} "
                        f"{res.info['score'].pov(stm) if 'score' in res.info else '?'} clk{max(clock[stm], 0)}")
        if clock[stm] < 0:
            result, reason = lose(stm), f"time forfeit {names[stm]}"
            break
        clock[stm] += inc_ms
        made[stm] += 1
        if reset_every and made[stm] % reset_every == 0:
            clock[stm] = tc_ms  # new moves-to-go period: a fresh allowance, like "40 moves in 15 min"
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
    pgn.headers.update({"Event": "nexarch sprt", "Round": round_tag, "White": white.name, "Black": black.name,
                        "Result": result, "Termination": reason,
                        "TimeControl": f"{reset_every}/{tc_ms // 1000}" if reset_every else f"{tc_ms/1000}+{inc_ms/1000}"})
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
    ap.add_argument("--base", required=True, help="baseline engine binary")
    ap.add_argument("--base-opt", action="append", default=[])
    ap.add_argument("--cand", required=True, help="candidate engine binary")
    ap.add_argument("--cand-opt", action="append", default=[])
    ap.add_argument("--net", default="nets/nexarch-g4.nnue")
    ap.add_argument("--book", default="openings/uho-8mvs.epd")
    ap.add_argument("--tc", default="8+0.08", help="seconds+increment")
    ap.add_argument("--elo0", type=float, default=0.0)
    ap.add_argument("--elo1", type=float, default=10.0)
    ap.add_argument("--alpha", type=float, default=0.05)
    ap.add_argument("--beta", type=float, default=0.05)
    ap.add_argument("--max-pairs", type=int, default=3000)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261127)
    ap.add_argument("--max-plies", type=int, default=400)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fixed", action="store_true", help="fixed-length run: report LLR but never stop on it")
    ap.add_argument("--llr", choices=("approx", "exact"), default="approx",
                    help="LLR statistic: 'approx' = normal approximation (historical default), "
                         "'exact' = multinomial GSPRT (sprt_stats.py)")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if "/" in args.tc:
        # "40/15" = 40 moves in 15 minutes: 15 min per move period, clock reset every 40 own moves.
        moves, mins = args.tc.split("/")
        reset_every = int(moves)
        tc_ms, inc_ms = int(float(mins) * 60000), 0
    else:
        base_tc, inc = args.tc.split("+")
        tc_ms, inc_ms = int(float(base_tc) * 1000), int(float(inc) * 1000)
        reset_every = 0
    common = {"Threads": 1, "Hash": 16, "EvalFile": args.net}
    base = Player("base", args.base, {**common, **parse_opt(args.base_opt)})
    cand = Player("cand", args.cand, {**common, **parse_opt(args.cand_opt)})
    lo = math.log(args.beta / (1 - args.alpha))
    hi = math.log((1 - args.beta) / args.alpha)

    sha = lambda p: subprocess.run(["sha256sum", p], capture_output=True, text=True).stdout.split()[0]
    config = {"base": args.base, "base_sha256": sha(args.base), "base_opts": base.opts,
              "cand": args.cand, "cand_sha256": sha(args.cand), "cand_opts": cand.opts,
              "net_sha256": sha(args.net), "book": args.book, "book_sha256": sha(args.book), "tc": args.tc,
              "elo0": args.elo0, "elo1": args.elo1, "alpha": args.alpha, "beta": args.beta,
              "llr_bounds": [lo, hi], "llr_method": args.llr, "fixed_length": args.fixed, "seed": args.seed, "concurrency": args.concurrency,
              "max_pairs": args.max_pairs, "host": platform.node(), "cpu": platform.processor() or platform.machine(),
              "cpus": os.cpu_count()}
    cfg_path = out / "config.json"
    if cfg_path.exists():
        old = json.loads(cfg_path.read_text())
        for k in ("base_sha256", "cand_sha256", "base_opts", "cand_opts", "net_sha256", "tc", "seed", "elo0", "elo1"):
            if old.get(k) != config[k]:
                raise SystemExit(f"refusing to resume: {k} changed ({old.get(k)} -> {config[k]})")
        if old.get("llr_method", "approx") != config["llr_method"]:
            raise SystemExit(f"refusing to resume: llr_method changed ({old.get('llr_method', 'approx')} -> {config['llr_method']})")
        if old.get("book_sha256") and old["book_sha256"] != config["book_sha256"]:
            raise SystemExit("refusing to resume: book changed")
    else:
        cfg_path.write_text(json.dumps(config, indent=2))

    fens = [" ".join(l.split()[:4]) + " 0 1" for l in Path(args.book).read_text().splitlines() if l.strip()]
    random.Random(args.seed).shuffle(fens)

    done = {}
    pairs_path = out / "pairs.jsonl"
    if pairs_path.exists():
        for line in pairs_path.read_text().splitlines():
            rec = json.loads(line)
            done[rec["pair"]] = rec
    lock = threading.Lock()
    scores = [done[k]["cand_pair_score"] for k in sorted(done)]
    state = {"stop": False, "decision": None}

    def decide():
        v = llr(scores, args.elo0, args.elo1, args.llr)
        if args.fixed:
            return v
        if v >= hi:
            state["decision"] = "H1 accepted (candidate stronger by ~elo1)"
        elif v <= lo:
            state["decision"] = "H0 accepted (no gain of elo1)"
        return v

    if decide() and state["decision"]:
        state["stop"] = True

    def run_pair(idx):
        if state["stop"] or idx in done:
            return
        fen = fens[idx % len(fens)]
        eb, ec = base.open(), cand.open()
        try:
            r1, why1, pgn1, st1 = play_game(cand, base, ec, eb, fen, tc_ms, inc_ms, args.max_plies, f"{idx}.1", reset_every)
            r2, why2, pgn2, st2 = play_game(base, cand, eb, ec, fen, tc_ms, inc_ms, args.max_plies, f"{idx}.2", reset_every)
        finally:
            eb.quit()
            ec.quit()
        val = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
        s = (val[r1] + (1 - val[r2])) / 2
        rec = {"pair": idx, "fen": fen, "g1": [r1, why1], "g2": [r2, why2], "cand_pair_score": s,
               "stats": merge_stats(st1, st2)}
        with lock:
            if state["stop"]:
                return
            with open(out / "games.pgn", "a") as f:
                f.write(pgn1 + "\n\n" + pgn2 + "\n\n")
            with open(pairs_path, "a") as f:
                f.write(json.dumps(rec) + "\n")
            done[idx] = rec
            scores.append(s)
            v = decide()
            n = len(scores)
            if n % 10 == 0 or state["decision"]:
                e, el, eh = elo_estimate(scores)
                penta = [sum(1 for x in scores if x == k / 4) for k in range(5)]
                print(f"pairs {n}  penta {penta}  elo {e:+.1f} ({el:+.1f}..{eh:+.1f})  LLR[{args.llr}] {v:.3f} [{lo:.2f},{hi:.2f}]",
                      flush=True)
            if state["decision"]:
                state["stop"] = True

    with ThreadPoolExecutor(args.concurrency) as ex:
        list(ex.map(run_pair, range(args.max_pairs)))

    e, el, eh = elo_estimate(scores) if scores else (0, 0, 0)
    penta = [sum(1 for x in scores if x == k / 4) for k in range(5)]
    games = [r for k in sorted(done) for r in (done[k]["g1"], done[k]["g2"])]
    summary = {"pairs": len(scores), "games": 2 * len(scores), "pentanomial": penta,
               "elo": e, "elo_95": [el, eh], "llr_method": args.llr, "llr": llr(scores, args.elo0, args.elo1, args.llr),
               "llr_approx": llr(scores, args.elo0, args.elo1, "approx"),
               "llr_exact": llr(scores, args.elo0, args.elo1, "exact"), "llr_bounds": [lo, hi],
               "decision": ("fixed-length run (no SPRT stopping)" if args.fixed else
                            state["decision"] or "inconclusive (max pairs reached)"),
               "terminations": {t: sum(1 for g in games if g[1] == t) for t in {g[1] for g in games}}}
    tot = {}
    for k in done:
        for name, o in done[k].get("stats", {}).items():
            t = tot.setdefault(name, {"moves": 0, "ms": 0, "depth": 0, "nodes": 0})
            for f in t:
                t[f] += o[f]
    summary["per_engine"] = {n: {"moves": t["moves"], "mean_ms_per_move": t["ms"] / max(t["moves"], 1),
                                 "mean_depth": t["depth"] / max(t["moves"], 1),
                                 "mean_nodes": t["nodes"] / max(t["moves"], 1)} for n, t in tot.items()}
    summary["time_forfeits"] = {n: sum(1 for g in games if g[1] == f"time forfeit {n}") for n in ("base", "cand")}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()

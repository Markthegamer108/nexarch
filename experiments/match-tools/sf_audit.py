"""Rate every logged Trident game with Stockfish 19 and list the horrible moves.

For each Trident move: Stockfish scores the position before the move, then the position after it.
Both scores are from Trident's point of view, so the difference is the centipawn loss of the move
the bot actually played. Mate scores are tracked separately (they are not centipawn losses).

Usage:
    python sf_audit.py games.pgn --nodes 60000 --workers 2 --min-loss 150 --out audit.jsonl

Writes one JSON row per game as it finishes and prints the worst moves and worst games. Games with
no moves are skipped. Chess960 is analysed too; Stockfish implements UCI_Chess960.
"""
import argparse
import json
import multiprocessing as mp
from pathlib import Path

import chess
import chess.engine
import chess.pgn

SF = Path("/home/mark/projects/nexarch/engines/bin/stockfish")
SF_NET = Path("/home/mark/projects/nexarch/engines/bin/nn-1a298aa575a0.nnue")
MATE_CP = 90000


def cp(score):
    """A PovScore in centipawns, mate scores mapped to +/-100000."""
    m = score.mate()
    if m is not None:
        v = 100000 - 100 * abs(m)
        return v if m > 0 else -v
    return score.score(mate_score=100000) or 0


def extract(path, limit, max_ply):
    """Turn PGN games into plain dicts the workers can analyse without the PGN module."""
    games = []
    with path.open() as fh:
        while True:
            game = chess.pgn.read_game(fh)
            if game is None:
                break
            headers = game.headers
            if "Trident-bot" not in (headers.get("White"), headers.get("Black")):
                continue
            trident_white = headers.get("White") == "Trident-bot"
            color = chess.WHITE if trident_white else chess.BLACK
            board = game.board()
            moves = []
            for move in game.mainline_moves():
                if board.turn == color and board.ply() <= max_ply:
                    moves.append([board.fen(), move.uci(), board.san(move), board.ply()])
                board.push(move)
            if not moves:
                continue
            games.append({
                "id": headers.get("GameId", "?"),
                "white": headers.get("White", "?"),
                "black": headers.get("Black", "?"),
                "opponent": headers.get("Black" if trident_white else "White", "?"),
                "result": headers.get("Result", "*"),
                "termination": headers.get("Termination", ""),
                "variant": headers.get("Variant", "Standard"),
                "tc": headers.get("TimeControl", ""),
                "color": "white" if trident_white else "black",
                "moves": moves,
            })
    return games[-limit:] if limit > 0 else games


def analyse_game(job):
    game, nodes = job
    engine = chess.engine.SimpleEngine.popen_uci(str(SF))
    engine.configure({"EvalFile": str(SF_NET), "Threads": 1, "Hash": 128})
    rows = []
    acpl_sum = acpl_n = 0
    try:
        for fen, uci, san, ply in game["moves"]:
            board = chess.Board(fen)
            if board.is_game_over():
                continue
            info = engine.analyse(board, chess.engine.Limit(nodes=nodes))
            if not info.get("pv"):
                continue
            best = info["pv"][0]
            best_san = board.san(best)
            best_cp = cp(info["score"].pov(board.turn))
            board.push_uci(uci)
            if board.is_checkmate():
                played_cp = 100000                    # Trident delivered mate
            elif board.is_game_over():
                played_cp = 0                         # stalemate / dead position
            else:
                after = engine.analyse(board, chess.engine.Limit(nodes=nodes))
                played_cp = cp(after["score"].pov(not board.turn))
            loss = max(0, best_cp - played_cp)
            mate = abs(best_cp) >= MATE_CP or abs(played_cp) >= MATE_CP
            if not mate:
                acpl_sum += loss
                acpl_n += 1
            rows.append({"ply": ply, "san": san, "best_san": best_san, "loss": loss,
                         "best_cp": best_cp, "played_cp": played_cp, "mate": mate})
    finally:
        engine.quit()
    game = dict(game)
    game.pop("moves", None)
    game["acpl"] = round(acpl_sum / acpl_n) if acpl_n else None
    game["moves"] = rows
    return game


def worker(job):
    try:
        return analyse_game(job)
    except Exception as e:                                  # keep the batch alive
        return {"id": job[0]["id"], "opponent": job[0].get("opponent", "?"),
                "color": job[0].get("color", "?"), "result": job[0].get("result", "*"),
                "tc": job[0].get("tc", ""), "termination": job[0].get("termination", ""),
                "variant": job[0].get("variant", ""), "acpl": None, "error": str(e), "moves": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pgn", type=Path)
    ap.add_argument("--nodes", type=int, default=60000)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--min-loss", type=int, default=150)
    ap.add_argument("--games", type=int, default=0, help="0 = every logged game")
    ap.add_argument("--max-ply", type=int, default=240)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    games = extract(args.pgn, args.games, args.max_ply)
    print(f"{len(games)} game(s) to analyse with Stockfish at {args.nodes} nodes", flush=True)
    results = []
    out = args.out.open("w") if args.out else None
    try:
        with mp.Pool(args.workers) as pool:
            for i, row in enumerate(pool.imap_unordered(worker, [(g, args.nodes) for g in games]), 1):
                results.append(row)
                if out:
                    out.write(json.dumps(row) + "\n")
                    out.flush()
                if i % 10 == 0 or i == len(games):
                    print(f"  {i}/{len(games)} games", flush=True)
    finally:
        if out:
            out.close()

    results.sort(key=lambda r: (r.get("acpl") if r.get("acpl") is not None else 9999), reverse=True)
    errors = [r for r in results if r.get("error")]
    for r in errors:
        print(f"  ERROR {r['id']}: {r['error']}")

    print("\n== worst games by ACPL (mate scores excluded) ==")
    for g in results[:20]:
        print(f"  {str(g.get('acpl', '?')):>5}  {g['id']}  {g['color'][0].upper()} vs "
              f"{g['opponent']:14} {g['result']:5} {g['tc']:8} {g['termination']}")

    worst = []
    for g in results:
        for m in g.get("moves", []):
            if not m["mate"] and m["loss"] >= args.min_loss:
                worst.append((m["loss"], g["id"], g["opponent"], g["result"], m))
    worst.sort(reverse=True)
    print(f"\n== {len(worst)} move(s) losing >= {args.min_loss} cp ==")
    for loss, gid, opp, result, m in worst[:60]:
        print(f"  {loss / 100:6.2f}  {gid} vs {opp:14} ({result})  "
              f"move {m['ply'] // 2 + 1:3}{'.' if m['ply'] % 2 == 0 else '...'} "
              f"{m['san']:8} best {m['best_san']:8} "
              f"({m['best_cp'] / 100:+.2f} -> {m['played_cp'] / 100:+.2f})")
    total = sum(1 for g in results for m in g.get("moves", []) if not m["mate"])
    print(f"\n{total} Trident moves scored; {len(worst)} above {args.min_loss} cp")


if __name__ == "__main__":
    main()

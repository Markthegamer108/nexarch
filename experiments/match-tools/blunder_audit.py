"""Find Trident's worst moves in recorded Lichess games, using the deployed net as the reference.

For every Trident move in a standard game, analyse the position once with the engine and net that
played it, then analyse the position after the move. A move that is not the engine's first choice
gets a centipawn loss. The list separates real blunders from two kinds of noise:

* mate-score "losses" (a lost endgame where mate in -6 becomes mate in -7 reads as 10000 cp), and
* book/opening choices, which the engine's own eval also rates slightly lower.

Usage:
    python blunder_audit.py games.pgn [--nodes 12000] [--games 12] [--min-loss 120]

Games whose Variant is not "Standard" are skipped: the engine does not implement UCI_Chess960.
"""
import argparse
from pathlib import Path

import chess
import chess.engine
import chess.pgn

ENGINE = Path("/home/mark/projects/trident/engine/trident")
NET = Path("/home/mark/projects/trident/nets/trident-g5.nnue")
MATE = 90000


def value(score, color):
    s = score.pov(color)
    if s.mate() is not None:
        return 100000 - abs(s.mate()) * 100
    return s.score(mate_score=100000) or 0


def read_games(path, limit):
    games = []
    with path.open() as fh:
        while True:
            game = chess.pgn.read_game(fh)
            if game is None:
                break
            if game.headers.get("Variant", "Standard") != "Standard":
                continue
            if "Trident-bot" in (game.headers.get("White"), game.headers.get("Black")):
                games.append(game)
    return games[-limit:]


def audit(engine, game, nodes, min_loss):
    gid = game.headers.get("GameId", "?")
    trident_white = game.headers.get("White") == "Trident-bot"
    color = chess.WHITE if trident_white else chess.BLACK
    opponent = game.headers.get("Black" if trident_white else "White")
    board = game.board()
    rows = []
    for move in game.mainline_moves():
        if board.turn != color:
            board.push(move)
            continue
        ply, san = board.ply(), board.san(move)
        info = engine.analyse(board, chess.engine.Limit(nodes=nodes))
        best = info["pv"][0]
        if move == best:
            board.push(move)
            continue
        best_san = board.san(best)
        best_v = value(info["score"], color)
        board.push(move)
        after = engine.analyse(board, chess.engine.Limit(nodes=nodes))
        played_v = -value(after["score"], not color)
        rows.append((best_v - played_v, ply, san, best_san, best_v, played_v))
        board.pop()
        board.push(move)

    real = sorted((r for r in rows if r[0] >= min_loss and abs(r[4]) < MATE and abs(r[5]) < MATE),
                  reverse=True)
    mates = sorted((r for r in rows if r[0] >= min_loss and (abs(r[4]) >= MATE or abs(r[5]) >= MATE)),
                   reverse=True)
    print(f"\n== {gid} vs {opponent} ({game.headers.get('Result')})  "
          f"blunders>={min_loss}cp: {len(real)}  mate-score swings: {len(mates)}")
    for loss, ply, san, best_san, bv, pv in real[:10]:
        print(f"  move {ply // 2 + 1:3}{'.' if ply % 2 == 0 else '...'} {san:8} "
              f"best {best_san:8} loss {loss / 100:6.2f}  "
              f"(best {bv / 100:+.2f}, played {pv / 100:+.2f})")
    return len(real), len(mates)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pgn", type=Path)
    ap.add_argument("--nodes", type=int, default=12000)
    ap.add_argument("--games", type=int, default=12, help="most recent N standard games")
    ap.add_argument("--min-loss", type=int, default=120)
    args = ap.parse_args()

    games = read_games(args.pgn, args.games)
    print(f"{len(games)} Trident standard game(s) from {args.pgn}")
    engine = chess.engine.SimpleEngine.popen_uci(ENGINE)
    engine.configure({"EvalFile": NET, "Hash": 128, "Threads": 1, "Gambits": False})
    total = mates = 0
    try:
        for game in games:
            r, m = audit(engine, game, args.nodes, args.min_loss)
            total += r
            mates += m
    finally:
        engine.quit()
    print(f"\n{total} real blunder(s), {mates} mate-score swing(s) over {len(games)} game(s)")


if __name__ == "__main__":
    main()

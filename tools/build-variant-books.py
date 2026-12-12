#!/usr/bin/env python
"""Build CC0 variant opening books from the lichess.org open database dumps.

Source: database.lichess.org (CC0) — one .pgn.zst per variant per month. For every
position in the first MAX_PLIES half-moves we track how often each move was played
and how often the player of that move went on to at least a draw. Only moves that
hold their own get weight, so trap lines that depend on the opponent's blunder do
not dominate the book, and known-bad moves are pushed out entirely.

Writes one JSON per variant into bot/books: {"<fen key>": {"<uci>": <weight>}}
where the fen key is board.fen().rsplit(" ",1)[0] (piece placement, turn,
castling, en-passant + variant extras such as three-check counts or crazyhouse
captured pieces) and weight is an integer number of (half-)points earned by the
mover.

Usage: .venv/bin/python tools/build-variant-books.py data/lichess-variants/*.pgn.zst
"""
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import zstandard

import chess
import chess.variant

MAX_PLIES = 10
MIN_GAMES = 30        # a move must appear this often before it can enter the book
MIN_SCORE = 40.0      # percent of points earned by its players, out of 100
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "bot" / "books"

# filename stem -> python-chess board class.
VARIANTS = {
    "atomic": chess.variant.AtomicBoard,
    "antichess": chess.variant.AntichessBoard,
    "threeCheck": chess.variant.ThreeCheckBoard,
    "crazyhouse": chess.variant.CrazyhouseBoard,
    "kingOfTheHill": chess.variant.KingOfTheHillBoard,
    "horde": chess.variant.HordeBoard,
    "racingKings": chess.variant.RacingKingsBoard,
}

RESULT_RE = re.compile(r'\[Result "([^"]+)"\]')
# A move-number token: 1.  1...  2.  2...  (digits, optionally followed by dots).
MOVE_NUM_RE = re.compile(r"^\d+[.]*$")
RESULTS = {"1-0": (1.0, 0.0), "0-1": (0.0, 1.0), "1/2-1/2": (0.5, 0.5)}


def key_of(board: chess.Board) -> str:
    # Must match the bot's lookup key exactly (variants.py book_move):
    # board.fen() with only the trailing fullmove-number field dropped.
    return board.fen().rsplit(" ", 1)[0]


def split_games(text: str):
    """Yield individual PGN game blocks (headers + movetext).

    Lichess dumps separate games with a single blank line and start every game at
    a new "[Event" line, so "\n\n[Event" is the reliable boundary.
    """
    parts = text.split("\n\n[Event")
    for i, part in enumerate(parts):
        yield ("[Event" + part) if i else part


def movetext(game: str) -> str:
    """Join all non-header, non-blank lines of a game block into one string."""
    return " ".join(
        ln for ln in game.splitlines() if ln.strip() and not ln.startswith("[")
    )


def process(path: Path) -> dict:
    variant = path.name.split("-")[0]
    cls = VARIANTS.get(variant)
    if cls is None:
        sys.exit(f"unknown variant from filename: {path.name}")

    raw = path.read_bytes()
    text = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw)).read().decode("utf-8", "ignore")

    # stats[key][uci] = [games, points]; points earned by the mover at that key.
    stats = defaultdict(lambda: defaultdict(lambda: [0, 0.0]))
    games = bad = 0
    for game in split_games(text):
        m = RESULT_RE.search(game)
        if not m:
            continue
        pts = RESULTS.get(m.group(1))
        if pts is None:
            continue
        mt = movetext(game)
        if not mt:
            continue
        board = cls()
        try:
            skip = False
            plies = 0
            for tok in mt.split():
                if skip:
                    if "}" in tok:
                        skip = False
                    continue
                if tok.startswith("{"):
                    skip = True
                    continue
                if tok.startswith("[") or MOVE_NUM_RE.match(tok):
                    continue
                if tok in ("1-0", "0-1", "1/2-1/2", "*"):
                    break
                san = tok.rstrip("!?")
                if not san:
                    continue
                move = board.parse_san(san)
                key = key_of(board)
                mover_white = board.turn == chess.WHITE
                entry = stats[key][move.uci()]
                entry[0] += 1
                entry[1] += pts[0 if mover_white else 1]
                board.push(move)
                plies += 1
                if plies >= MAX_PLIES:
                    break
            games += 1
        except ValueError:
            bad += 1
            continue

    book = {}
    for key, moves in stats.items():
        kept = {}
        for uci, (n, p) in moves.items():
            if n < MIN_GAMES:
                continue
            if 100.0 * p / n >= MIN_SCORE:
                kept[uci] = int(p * 100)
        if kept:
            book[key] = kept

    print(f"{variant}: {games} games ok ({bad} dropped), {len(book)} book positions")
    return book


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for arg in sys.argv[1:]:
        path = Path(arg)
        book = process(path)
        variant = path.name.split("-")[0]
        out = OUT / f"{variant}.json"
        out.write_text(json.dumps(book, separators=(",", ":")))
        print(f"  wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

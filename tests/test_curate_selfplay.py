import sys
import tempfile
import unittest
from pathlib import Path

import chess
import chess.pgn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from curate_selfplay import curate_pgn, game_signature


def game_pgn(moves, result):
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    game = chess.pgn.Game.from_board(board)
    game.headers["Result"] = result
    return game


def write_games(path, games):
    with open(path, "w") as f:
        for g in games:
            print(g, file=f, end="\n\n")


class CurateSelfplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def curate(self, games, **kw):
        src = self.dir / "in.pgn"
        dst = self.dir / "out.pgn"
        write_games(src, games)
        stats = curate_pgn(
            str(src), str(dst),
            min_moves=kw.get("min_moves", 2),
            min_entropy=kw.get("min_entropy", 0.0),
            blunder_threshold_cp=kw.get("blunder_threshold_cp", -1),
            max_games=kw.get("max_games", 0),
            balance_results=kw.get("balance_results", False),
        )
        return stats, dst.read_text()

    def test_draws_and_short_games_are_rejected(self):
        games = [
            game_pgn(["e2e4", "e7e5"], "1/2-1/2"),
            game_pgn(["d2d4"], "1-0"),
            game_pgn(["c2c4", "c7c5", "g1f3"], "0-1"),
        ]
        stats, text = self.curate(games)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["written"], 1)
        self.assertEqual(stats["skipped_draw"], 1)
        self.assertEqual(stats["skipped_short"], 1)
        self.assertIn("0-1", text)

    def test_exact_duplicate_games_are_collapsed(self):
        game = game_pgn(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"], "1-0")
        stats, text = self.curate([game, game_pgn(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"], "1-0")])
        self.assertEqual(stats["written"], 1)
        self.assertEqual(stats["skipped_dup"], 1)
        self.assertEqual(text.count("[Event"), 1)

    def test_shared_openings_are_not_collapsed(self):
        a = game_pgn(["e2e4", "e7e5", "g1f3", "b8c6", "f1b5"], "1-0")
        b = game_pgn(["e2e4", "e7e5", "g1f3", "b8c6", "f1c4"], "0-1")
        self.assertNotEqual(game_signature(a), game_signature(b))
        stats, text = self.curate([a, b])
        self.assertEqual(stats["written"], 2)
        self.assertEqual(stats["skipped_dup"], 0)
        self.assertEqual(text.count("[Event"), 2)

    def test_low_entropy_filter(self):
        games = [game_pgn(["e2e4", "e7e5", "g1f3"], "1-0")]
        stats, text = self.curate(games, min_entropy=100.0)
        self.assertEqual(stats["written"], 0)
        self.assertEqual(stats["skipped_low_entropy"], 1)
        self.assertEqual(text, "")

    def test_max_games_stops_writing(self):
        games = [game_pgn(["e2e4", "e7e5", m], "1-0") for m in ("g1f3", "b1c3", "f1c4", "d2d4")]
        stats, text = self.curate(games, max_games=2)
        self.assertEqual(stats["written"], 2)
        self.assertEqual(text.count("[Event"), 2)

    def test_result_balance_caps_one_side(self):
        games = []
        for move in ("g1f3", "b1c3", "f1c4", "f1b5", "d2d4", "a2a3", "a2a4", "h2h3",
                     "h2h4", "g2g3", "g2g4", "b2b3", "b2b4", "c2c3"):
            games.append(game_pgn(["e2e4", "e7e5", move], "1-0"))
        games.append(game_pgn(["e2e4", "e7e5", "d2d3"], "0-1"))
        stats, text = self.curate(games, balance_results=True)
        self.assertGreater(stats["skipped_balance"], 0)
        self.assertLess(stats["written"], stats["dedup_pass"])
        self.assertIn("0-1", text)


if __name__ == "__main__":
    unittest.main()

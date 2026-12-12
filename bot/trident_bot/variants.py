"""Variant rules the Trident engine does not implement, played with a small search.

The engine understands standard chess and Chess960. Lichess's other variants change
the rules themselves (drops, explosions, forced captures, different win conditions),
so those games are played here with python-chess's rule engine and a compact
alpha-beta search whose evaluation knows what each variant rewards. It is
deliberately small: correctness and a legal, sensible move within the clock matter
more than depth, and the variant pools are shallow.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import chess
import chess.engine
import chess.variant

# CC0 opening books built from the lichess.org open database (database.lichess.org),
# one JSON per variant: {"<fen key>": {"<uci>": <weight>}}. Weight is how often the
# move kept its player at or above a draw, so trap lines that only win when the
# opponent blunders do not dominate.
BOOK_DIR = Path(__file__).resolve().parent.parent / "books"
_books: Dict[str, Dict[str, Dict[str, int]]] = {}


def book_move(board: chess.Board, rng=None) -> Optional[chess.Move]:
    variant = VARIANT_NAME_BY_CLASS.get(type(board))
    if variant is None:
        return None
    book = _books.get(variant)
    if book is None:
        path = BOOK_DIR / f"{variant}.json"
        try:
            book = json.loads(path.read_text()) if path.is_file() else {}
        except Exception:
            book = {}
        _books[variant] = book
    if not book:
        return None
    fen = board.fen().rsplit(" ", 1)[0]          # piece placement, turn, castling, ep
    moves = book.get(fen)
    if not moves:
        return None
    rng = rng or random
    total = sum(moves.values())
    pick = rng.uniform(0, total)
    for uci, weight in sorted(moves.items()):
        pick -= weight
        if pick <= 0:
            move = chess.Move.from_uci(uci)
            return move if move in board.legal_moves else None
    return None


# Lichess variant key -> python-chess board class. Standard and Chess960 stay on
# chess.Board (the engine plays those), so they are not listed here.
VARIANT_BOARDS: Dict[str, type] = {
    "kingOfTheHill": chess.variant.KingOfTheHillBoard,
    "threeCheck": chess.variant.ThreeCheckBoard,
    "antichess": chess.variant.AntichessBoard,
    "atomic": chess.variant.AtomicBoard,
    "horde": chess.variant.HordeBoard,
    "racingKings": chess.variant.RacingKingsBoard,
    "crazyhouse": chess.variant.CrazyhouseBoard,
}

VARIANT_NAME_BY_CLASS = {cls: key for key, cls in VARIANT_BOARDS.items()}

MATE = 30000
CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)
VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
          chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}
ATOMIC_VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300,
                 chess.ROOK: 400, chess.QUEEN: 800, chess.KING: 0}
ANTICHESS_VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300,
                    chess.ROOK: 400, chess.QUEEN: 700, chess.KING: 250}


def make_board(variant: str, fen: Optional[str] = None) -> chess.Board:
    cls = VARIANT_BOARDS.get(variant)
    if cls is None:
        raise ValueError(f"not a python-chess variant: {variant}")
    return cls(fen) if fen else cls()


def _is_variant(board: chess.Board, *names: str) -> bool:
    cls = type(board)
    return any(cls.__name__ == name for name in names)


def _material(board: chess.Board, color: chess.Color, values: Dict[int, int]) -> int:
    total = 0
    for piece_type, value in values.items():
        if value:
            total += value * len(board.pieces(piece_type, color))
    return total


def _center_distance(square: int) -> int:
    file = chess.square_file(square)
    rank = chess.square_rank(square)
    return min(max(abs(file - chess.square_file(c)), abs(rank - chess.square_rank(c))) for c in CENTER)


def _pocket_value(board: chess.Board, color: chess.Color) -> int:
    pockets = getattr(board, "pockets", None)
    if not pockets:
        return 0
    pocket = pockets[color]
    total = 0
    for piece_type, value in VALUES.items():
        if value:
            total += value * pocket.count(piece_type)
    return total


NUKE_THREAT = 450      # a capturable piece sitting next to our king is a hanging nuke
NUKE_CONTACT = 120     # an enemy piece merely parked in our king's blast radius

def evaluate_white(board: chess.Board) -> int:
    """A static score in centipawns from White's point of view."""
    if _is_variant(board, "AntichessBoard"):
        # Losing every piece wins: material is a liability. Forced captures make the
        # search see the exchanges without a separate mobility term.
        material = _material(board, chess.WHITE, ANTICHESS_VALUES) - \
            _material(board, chess.BLACK, ANTICHESS_VALUES)
        return -material

    if _is_variant(board, "AtomicBoard"):
        material = _material(board, chess.WHITE, ATOMIC_VALUES) - \
            _material(board, chess.BLACK, ATOMIC_VALUES)
        score = material
        for color, sign in ((chess.WHITE, 1), (chess.BLACK, -1)):
            king = board.king(not color)
            if king is None:
                continue
            ring = chess.SquareSet(chess.BB_KING_ATTACKS[king])
            for piece_type, value in ATOMIC_VALUES.items():
                if not value:
                    continue
                if board.pieces(piece_type, color) & ring:
                    score += sign * value // 10
            # The one-move king explosion is what atomic games turn on. Our piece
            # parked in the enemy king's blast radius is a threat, and a defender of
            # theirs that we can capture there is nearly a mate: the shallow search
            # misses these tactics, so the eval charges real material for them.
            score += sign * NUKE_CONTACT * len(chess.SquareSet(board.occupied_co[color]) & ring)
            for s in chess.SquareSet(board.occupied_co[not color]) & ring:
                victim = board.piece_type_at(s)
                if victim is not None and board.attackers(color, s):
                    score += sign * (NUKE_THREAT + ATOMIC_VALUES.get(victim, 0) // 4)
        return score

    if _is_variant(board, "HordeBoard"):
        material = _material(board, chess.WHITE, VALUES) - \
            _material(board, chess.BLACK, VALUES)
        pawns = board.pieces(chess.PAWN, chess.WHITE)
        push = sum(4 * rank * int(pawns & chess.BB_RANKS[rank]).bit_count() for rank in range(8))
        return material + push

    if _is_variant(board, "RacingKingsBoard"):
        white_king, black_king = board.king(chess.WHITE), board.king(chess.BLACK)
        progress = 0
        if white_king is not None:
            progress += 180 * chess.square_rank(white_king)
        if black_king is not None:
            progress -= 180 * chess.square_rank(black_king)
        material = _material(board, chess.WHITE, VALUES) - \
            _material(board, chess.BLACK, VALUES)
        return material // 2 + progress

    if _is_variant(board, "KingOfTheHillBoard"):
        white_king, black_king = board.king(chess.WHITE), board.king(chess.BLACK)
        score = 0
        if white_king is not None:
            score += 55 * (7 - _center_distance(white_king))
        if black_king is not None:
            score -= 55 * (7 - _center_distance(black_king))
        return _material(board, chess.WHITE, VALUES) - \
            _material(board, chess.BLACK, VALUES) + score

    if _is_variant(board, "ThreeCheckBoard"):
        white_left, black_left = board.remaining_checks
        checks = 70 * ((3 - black_left) - (3 - white_left))
        return _material(board, chess.WHITE, VALUES) - \
            _material(board, chess.BLACK, VALUES) + checks

    if _is_variant(board, "CrazyhouseBoard"):
        # Pieces in hand are worth nearly as much as pieces on the board.
        material = _material(board, chess.WHITE, VALUES) - \
            _material(board, chess.BLACK, VALUES)
        pockets = (_pocket_value(board, chess.WHITE) - _pocket_value(board, chess.BLACK)) * 9 // 10
        return material + pockets

    return _material(board, chess.WHITE, VALUES) - _material(board, chess.BLACK, VALUES)


class _Timeout(Exception):
    pass


class VariantSearch:
    def __init__(self, board: chess.Board, seconds: float, noise: int = 2):
        self.root = board.copy(stack=False)
        self.deadline = time.monotonic() + max(0.05, seconds)
        self.noise = noise
        self.nodes = 0
        self.board = self.root.copy(stack=False)
        self.variant = self._variant_name(self.root)
        # Transposition table: key -> (depth, flag, score, move). flag 0 exact, 1 lower, 2 upper.
        # Mate scores depend on the path, so they are never stored.
        self.tt: Dict[int, Tuple[int, int, int, Optional[chess.Move]]] = {}

    @staticmethod
    def _variant_name(board: chess.Board) -> str:
        return type(board).__name__.replace("Board", "").lower()

    def _check(self) -> None:
        self.nodes += 1
        # A few nodes can be slow on python-chess 2.x, so poll often: an overrun here
        # is a move played after the flag fell, not just a lost half-second.
        if (self.nodes & 7) == 0 and time.monotonic() >= self.deadline:
            raise _Timeout

    def _move_order(self, move: chess.Move) -> int:
        board = self.board
        score = 0
        if move.promotion:
            score += 800 + VALUES.get(move.promotion, 0)
        if move.drop:
            score += 60 + VALUES.get(move.drop, 0) // 4
            if self.variant == "crazyhouse":
                score += 20
        if board.is_capture(move):
            victim = board.piece_at(move.to_square)
            if victim is None and board.is_en_passant(move):
                victim = chess.Piece(chess.PAWN, not board.turn)
            score += 1000
            if victim is not None:
                score += 10 * VALUES.get(victim.piece_type, 0) - VALUES.get(board.piece_at(move.from_square).piece_type, 0) // 10
        if self.variant == "kingofthehill":
            piece = board.piece_at(move.from_square)
            if piece is not None and piece.piece_type == chess.KING:
                score += 500 - 60 * _center_distance(move.to_square)
        elif self.variant == "racingkings":
            piece = board.piece_at(move.from_square)
            if piece is not None and piece.piece_type == chess.KING:
                gain = chess.square_rank(move.to_square)
                score += 300 + 80 * gain
        elif self.variant == "threecheck":
            if board.gives_check(move):
                score += 300
        elif self.variant == "antichess":
            if board.is_capture(move):
                score += 300
        elif self.variant == "atomic":
            if board.is_capture(move):
                score += 200
        if board.is_castling(move):
            score += 40
        return score

    def _eval(self) -> int:
        score = evaluate_white(self.board)
        if self.board.turn == chess.BLACK:
            score = -score
        if self.noise:
            score += (self.nodes * 7919) % (2 * self.noise + 1) - self.noise
        return score

    def _terminal_score(self) -> Optional[int]:
        """Variant endings only; mate/stalemate are handled where legal moves are known."""
        if not self.board.is_variant_end():
            return None
        outcome = self.board.outcome()
        if outcome is None:
            return None
        if outcome.winner is None:
            return 0
        return MATE - self.board.ply() if outcome.winner == self.board.turn else -MATE + self.board.ply()

    def _no_moves_score(self) -> int:
        outcome = self.board.outcome()
        if outcome is None:
            return 0
        if outcome.winner is None:
            return 0
        return MATE - self.board.ply() if outcome.winner == self.board.turn else -MATE + self.board.ply()

    def _quiesce(self, alpha: int, beta: int, depth: int) -> int:
        self._check()
        terminal = self._terminal_score()
        if terminal is not None:
            return terminal
        in_check = self.board.is_check()
        if in_check:
            moves = list(self.board.legal_moves)
            if not moves:
                return self._no_moves_score()
        else:
            if not any(self.board.legal_moves):
                return self._no_moves_score()      # stalemate (or a variant loss without check)
            moves = None
        stand = self._eval()
        if depth < 0:
            return stand
        if depth <= 0 and not in_check:
            return stand
        if stand >= beta:
            return beta
        if stand > alpha:
            alpha = stand
        if moves is None:
            moves = [m for m in self.board.legal_moves if self.board.is_capture(m) or m.promotion]
        moves.sort(key=self._move_order, reverse=True)
        for move in moves[:24]:
            self.board.push(move)
            score = -self._quiesce(-beta, -alpha, depth - 1)
            self.board.pop()
            if score >= beta:
                return beta
            if score > alpha:
                alpha = score
        return alpha

    def _negamax(self, depth: int, alpha: int, beta: int) -> int:
        self._check()
        terminal = self._terminal_score()
        if terminal is not None:
            return terminal
        if depth <= 0:
            return self._quiesce(alpha, beta, 2)
        key = self.board._transposition_key()
        entry = self.tt.get(key)
        tt_move = None
        if entry is not None:
            e_depth, e_flag, e_score, e_move = entry
            tt_move = e_move
            if e_depth >= depth and abs(e_score) < MATE - 1000:
                if e_flag == 0:
                    return e_score
                if e_flag == 1 and e_score >= beta:
                    return e_score
                if e_flag == 2 and e_score <= alpha:
                    return e_score
        moves = list(self.board.legal_moves)
        if not moves:
            return self._no_moves_score()
        if tt_move in moves:
            moves.remove(tt_move)
            moves.insert(0, tt_move)
        best = -MATE
        best_move: Optional[chess.Move] = None
        moves.sort(key=self._move_order, reverse=True)
        flag = 2                                     # upper bound unless a move raises alpha
        for move in moves:
            self.board.push(move)
            score = -self._negamax(depth - 1, -beta, -alpha)
            self.board.pop()
            if score > best:
                best, best_move = score, move
            if score > alpha:
                alpha = score
                flag = 0
            if alpha >= beta:
                flag = 1
                break
        if abs(best) < MATE - 1000:
            self.tt[key] = (depth, flag, best, best_move)
        return best

    def _root(self, depth: int) -> Tuple[Optional[chess.Move], int, List[chess.Move]]:
        moves = list(self.board.legal_moves)
        if not moves:
            return None, -MATE, []
        moves.sort(key=self._move_order, reverse=True)
        alpha, best_score = -MATE, -MATE
        best_move: Optional[chess.Move] = None
        for move in moves:
            if time.monotonic() >= self.deadline:
                raise _Timeout
            self.board.push(move)
            # The window is [alpha, MATE], so a move that fails low returns a score
            # clamped to alpha, not its true score. Treating that as a "tie" once
            # made the bot randomly pick losing moves (e.g. 4...Nc5 hanging a knight
            # in a live King of the Hill game): only a strict improvement is exact.
            score = -self._negamax(depth - 1, -MATE, -alpha)
            self.board.pop()
            if score > best_score:
                best_move, best_score = move, score
            if score > alpha:
                alpha = score
        return (best_move if best_move is not None else moves[0]), best_score, \
            ([best_move] if best_move is not None else [])

    def search(self, max_depth: int = 6, rng=None) -> Dict[str, object]:
        import random as _random
        rng = rng or _random.Random()
        self.board = self.root.copy(stack=False)
        fallback = None
        legal = list(self.board.legal_moves)
        if legal:
            legal.sort(key=self._move_order, reverse=True)
            fallback = legal[0]
        best_move: Optional[chess.Move] = fallback
        best_score = 0
        best_moves: List[chess.Move] = []
        completed = 0
        for depth in range(1, max_depth + 1):
            try:
                move, score, ties = self._root(depth)
            except _Timeout:
                break
            if move is not None:
                best_move, best_score, best_moves = move, score, ties
                completed = depth
            if time.monotonic() >= self.deadline:
                break
        if len(best_moves) > 1 and completed >= 2 and abs(best_score) < MATE // 2:
            # Defensive: _root only ever reports a single exact best move, so this
            # stays inert; keeping the rng draw would reintroduce the fail-low bug.
            best_move = best_moves[0]
        return {"move": best_move, "score": best_score, "depth": completed, "nodes": self.nodes}


def choose_move(board: chess.Board, seconds: float, rng=None, max_depth: int = 8) -> Dict[str, object]:
    """Pick a legal move for a variant position; the score is from White's point of view."""
    book = book_move(board, rng)
    if book is not None:
        return {"move": book, "score": 0, "depth": 0, "nodes": 0, "book": True}
    return VariantSearch(board, seconds).search(max_depth=max_depth, rng=rng)


def info_for_talk(score_cp: int, depth: int) -> Dict[str, object]:
    """Shape the search result like the engine's info dict for the chat lines."""
    return {
        "score": chess.engine.PovScore(chess.engine.Cp(int(score_cp)), chess.WHITE),
        "depth": depth,
    }

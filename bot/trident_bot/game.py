"""One Lichess game: the game stream, Trident's moves, and what Trident says about them."""

from __future__ import annotations

import logging
import random
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import chess
import chess.engine

from .config import contempt_for_rating, parse_engine_options
from .lichess import LichessAuthError
from .talk import TalkState
from . import variants

log = logging.getLogger("trident.game")

FINAL = {"aborted", "mate", "resign", "stalemate", "timeout", "draw", "outoftime", "cheat", "noStart",
         "unknownFinish", "insufficientMaterialClaim", "variantEnd"}
# Standard rules, Chess960 (castling from arbitrary rook files), and the Lichess variants
# played by the small python-chess search: drops, explosions, forced captures and the
# variant win conditions are unknown to the Trident engine, so those games never spawn it.
SUPPORTED_VARIANTS = {"standard", "fromPosition", "chess960"} | set(variants.VARIANT_BOARDS)
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
NAMES = {chess.PAWN: "pawn", chess.KNIGHT: "knight", chess.BISHOP: "bishop", chess.ROOK: "rook",
         chess.QUEEN: "queen", chess.KING: "king"}
MATE_CP = 100000
LOW_TIME_MS = 10000
# nudges while the opponent thinks: (seconds waited, category); only in games of 3 minutes or more
IDLE = ((25, "idle_short"), (70, "idle_long"), (170, "idle_very_long"))


def allocate_time(my_ms: int, inc_ms: int, max_move: float, min_move: float, ply: int = 0,
                  endgame: bool = False) -> float:
    """A safe think time from the server clock: never risks the flag.

    The budget is spread over the moves we expect still to play. With an increment we can spend
    more per move (the clock refills), and in the endgame we spend a little more again, because a
    single wrong king-and-pawn decision is unrecoverable. Games without an increment keep the old,
    conservative spread so the flag is never at risk.
    """
    remaining = max(0.05, (max(0, my_ms) - 250) / 1000.0)
    inc = max(0, inc_ms) / 1000.0
    if my_ms <= LOW_TIME_MS:
        # Low clock: move fast. With an increment, spend at most half of it (and a quarter of the
        # remaining clock), so every move adds time instead of draining it.
        return min(max_move, max(min_move, min(inc * 0.5, remaining * 0.25)))
    if inc > 0:
        moves_left = 32.0                         # the increment refills the clock: spread it wider
        if endgame:
            moves_left = 26.0                     # technique matters most when few pieces remain
    else:
        moves_left = 45.0                         # no refill: keep the conservative spread
        if endgame:
            moves_left = 39.0
    base = remaining / moves_left + inc * 0.8
    if ply < 4:                                   # a little more for the first moves (scaled: UltraBullet too)
        base = max(base, min(1.0, remaining * 0.05))
    # Never commit more than a quarter of what is on the clock to one move.
    return max(min_move, min(max_move, base, remaining * 0.25))


def is_endgame(board: chess.Board) -> bool:
    material = sum(VALUES[p] * len(board.pieces(p, c))
                   for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) for c in chess.COLORS)
    return material <= 13


def choose_category(ctx: Dict[str, Any], flags: Dict[str, bool], rng: random.Random) -> Tuple[str, bool]:
    """What Trident talks about after its move, and whether the line may skip the pause between lines."""
    mate = ctx.get("mate_for")
    if mate is not None and mate > 0:
        if not flags.get("mate_found"):
            flags["mate_found"] = True
            return "mate_found", True
        if rng.random() < 0.6:
            return "mate_soon", False
    if mate is not None and mate < 0 and not flags.get("opp_has_mate"):
        flags["opp_has_mate"] = True
        return "opp_has_mate", True
    swing = ctx.get("swing")
    settled = swing is not None and ctx.get("ply", 0) > 6
    if settled and swing >= 300:
        return "opp_blunder", True
    if ctx.get("check"):
        return "check", False
    if ctx.get("promotion"):
        return "promote", True
    if ctx.get("capture"):
        return "capture", False
    if settled and swing >= 120:
        return "opp_slip", False
    if settled and swing <= -150:
        return "opp_good", True
    if ctx.get("castle"):
        return "castle", False
    if ctx.get("opp_low") and not flags.get("opp_low_time"):
        flags["opp_low_time"] = True
        return "opp_low_time", True
    if ctx.get("self_low") and not flags.get("self_low_time"):
        flags["self_low_time"] = True
        return "self_low_time", True
    cp = ctx.get("cp")
    state = None
    if ctx.get("ply", 0) <= 12:
        state = "opening"
    elif cp is not None and cp >= 600:
        state = "crushing"
    elif cp is not None and cp >= 200:
        state = "winning"
    elif cp is not None and cp <= -200:
        state = "losing"
    elif ctx.get("endgame"):
        state = "endgame"
    if state and rng.random() < 0.55:
        return state, False
    return "quiet", False


class GameSession(threading.Thread):
    def __init__(self, bot, game_id: str, info: Optional[Dict[str, Any]] = None):
        super().__init__(daemon=True, name=f"game-{game_id}")
        self.bot = bot
        self.api = bot.api
        self.cfg = bot.cfg
        self.talker = bot.talker
        self.game_id = game_id
        self.info = info or {}
        self.stop_evt = threading.Event()
        self.engine: Optional[chess.engine.SimpleEngine] = None
        self.board = chess.Board()
        self.initial_fen: Optional[str] = None
        self.variant = "standard"
        self.chess960 = False
        self.python_variant = False
        self.slow = self.info.get("speed") == "correspondence"   # no clock (correspondence, unlimited)
        self.my_color: chess.Color = chess.WHITE
        self.opponent = str((self.info.get("opponent") or {}).get("username") or "friend")
        self.opponent_is_bot = str((self.info.get("opponent") or {}).get("title") or "").upper() == "BOT"
        self.opponent_rating = 0
        self.initial_ms = 0
        self.inc_ms = 0
        self.clocks: Tuple[int, int] = (0, 0)          # white, black (ms)
        self.status = "started"
        self.moves_text = ""
        self.sans: List[str] = []
        self.ended = False
        self.result: Optional[str] = None
        self.talk = TalkState()
        self.flags: Dict[str, bool] = {}
        self.expected_cp: Optional[int] = None
        self.their_turn_since = time.monotonic()
        self.idle_level = 0
        self.draw_offered = False
        self.takeback_asked = False
        self.claim_at: Optional[float] = None
        self.rng = random.Random()
        self._key: Optional[str] = None
        self._lock = threading.RLock()
        self._greeted = False

    # -- the thread ---------------------------------------------------------------------------
    def run(self) -> None:
        try:
            threading.Thread(target=self._watch, daemon=True, name=f"watch-{self.game_id}").start()
            for ev in self.api.stream_game(self.game_id, self.stop_evt):
                kind = ev.get("type")
                if kind == "gameFull":
                    self._on_full(ev)
                elif kind == "gameState":
                    self._apply_state(ev)
                    self._maybe_move()
                elif kind == "chatLine":
                    self._on_chat(ev)
                elif kind == "opponentGone":
                    self._on_gone(ev)
                if self.ended or self.stop_evt.is_set():
                    break
        except LichessAuthError:
            log.error("game %s: Lichess rejected the token", self.game_id)
        except Exception:
            log.exception("game %s failed", self.game_id)
        finally:
            self._finish()

    def stop(self, resign: bool = False) -> None:
        if resign and not self.ended and self.status == "started":
            try:
                self.talker.say_now(self, "goodbye")
            except Exception:
                pass
            try:
                self.api.resign(self.game_id)
                log.info("game %s: resigned (shutting down)", self.game_id)
            except Exception as e:
                log.info("game %s: could not resign: %s", self.game_id, e)
        self.stop_evt.set()

    def _ensure_engine(self) -> chess.engine.SimpleEngine:
        if self.engine is None:
            path = self.bot.engine_path
            engine = chess.engine.SimpleEngine.popen_uci(str(path), cwd=str(path.parent), timeout=20.0)
            want: Dict[str, Any] = {"Hash": self.cfg.hash_mb, "Threads": self.cfg.threads, "Move Overhead": 100,
                                    "Gambits": bool(self.cfg.gambits)}
            book = path.parent / "gambits-cc0.book"
            if self.cfg.gambits and book.is_file():
                want["GambitBook"] = str(book)
            # Chess960: do NOT set UCI_Chess960 here. python-chess marks it "automatically
            # managed" and configure() raises EngineError on it. Instead it is synced per
            # position: every play()/search() sends `setoption UCI_Chess960` to match the
            # board's chess960 flag. new_board() creates chess960 boards for 960 games, so
            # the engine's 960 movegen (king-to-rook castling) is always active when it
            # matters. The engine binary just has to *support* the option.
            if self.cfg.contempt:
                want["Contempt"] = contempt_for_rating(self.opponent_rating, self.cfg.contempt)
            for key, value in parse_engine_options(self.cfg.engine_options).items():
                want[key] = value                  # explicit operator overrides win over the built-ins
            options = {k: v for k, v in want.items() if k in engine.options}
            if options:
                engine.configure(options)
            self.engine = engine
        return self.engine

    def _close_engine(self) -> None:
        if self.engine is not None:
            try:
                self.engine.quit()
            except Exception:
                pass
            self.engine = None

    def _finish(self) -> None:
        self.stop_evt.set()
        self._close_engine()
        self.bot.game_done(self)

    # -- game events --------------------------------------------------------------------------
    def _on_full(self, ev: Dict[str, Any]) -> None:
        self.variant = str((ev.get("variant") or {}).get("key") or "standard")
        if self.variant not in SUPPORTED_VARIANTS:
            self._abort(f"variant {self.variant}")
            return
        self.chess960 = self.variant == "chess960"
        self.python_variant = self.variant in variants.VARIANT_BOARDS
        fen = ev.get("initialFen")
        self.initial_fen = None if not fen or fen == "startpos" else str(fen)
        white, black = ev.get("white") or {}, ev.get("black") or {}
        me = (self.api.username or "").lower()
        if me and str(white.get("id", "")).lower() == me:
            self.my_color = chess.WHITE
        elif me and str(black.get("id", "")).lower() == me:
            self.my_color = chess.BLACK
        else:
            self.my_color = chess.BLACK if str(self.info.get("color", "")).lower() == "black" else chess.WHITE
        opp = black if self.my_color == chess.WHITE else white
        self.opponent = str(opp.get("name") or opp.get("id") or self.opponent)
        self.opponent_is_bot = str(opp.get("title") or "").upper() == "BOT"
        self.opponent_rating = int(opp.get("rating") or 0)
        clock = ev.get("clock")
        self.slow = not clock
        self.initial_ms = int((clock or {}).get("initial") or 0)
        self.inc_ms = int((clock or {}).get("increment") or 0)
        self._apply_state(ev.get("state") or {})
        if self.slow:
            pace = f"{ev['daysPerTurn']} days/move" if ev.get("daysPerTurn") else "unlimited"
        else:
            pace = f"{self.initial_ms / 60000:g}+{self.inc_ms // 1000}"
        log.info("game %s: Trident (%s) vs %s (%s), %s %s", self.game_id,
                 "white" if self.my_color == chess.WHITE else "black", self.opponent,
                 self.opponent_rating or "?", self.variant, pace)
        if not self.slow and not self.ended and not self.python_variant:
            try:
                self._ensure_engine()                 # warm before the first move of a live game
            except Exception as e:
                log.warning("game %s: engine did not start: %s", self.game_id, e)
        if not self._greeted and not self.ended and not self.board.move_stack:
            self._greeted = True
            again = self.bot.met_recently(self.opponent)
            self.talker.comment(self, "greeting_again" if again else "greeting", urgent=True)
        self.their_turn_since = time.monotonic()
        self._maybe_move()

    def _apply_state(self, state: Dict[str, Any]) -> None:
        self.status = str(state.get("status") or self.status or "started")
        if state.get("wtime") is not None:
            self.clocks = (int(state.get("wtime") or 0), int(state.get("btime") or 0))
        moves = str(state.get("moves") or "")
        if moves != self.moves_text:
            self.moves_text = moves
            self._rebuild(moves)
            if self.board.turn != self.my_color:
                self.their_turn_since = time.monotonic()
                self.idle_level = 0
        if self.status == "started":
            self._offers(state)
        if self.status in FINAL:
            self._game_over(state)

    def new_board(self) -> chess.Board:
        cls = variants.VARIANT_BOARDS.get(self.variant)
        if cls is not None:
            return cls(self.initial_fen) if self.initial_fen else cls()
        if self.initial_fen:
            return chess.Board(self.initial_fen, chess960=self.chess960)
        return chess.Board(chess960=self.chess960)

    def engine_board(self) -> chess.Board:
        """The position as Trident sees it, castling rights included. In Chess960 the engine
        receives the Shredder-FEN rights and uses the king-to-rook UCI encoding."""
        return self.board.copy()

    def _rebuild(self, moves: str) -> None:
        board = self.new_board()
        sans: List[str] = []
        for uci in moves.split():
            try:
                move = board.parse_uci(uci)
            except ValueError as e:
                log.warning("game %s: unreadable move %r (%s)", self.game_id, uci, e)
                self._abort("unreadable move")
                return
            sans.append(board.san(move))
            board.push(move)
        self.board, self.sans = board, sans

    def _offers(self, state: Dict[str, Any]) -> None:
        them = "b" if self.my_color == chess.WHITE else "w"
        if state.get(f"{them}draw"):
            if not self.draw_offered:
                self.draw_offered = True
                self.talker.comment(self, "draw_offer", urgent=True)     # declined by playing on
        else:
            self.draw_offered = False
        if state.get(f"{them}takeback"):
            if not self.takeback_asked:
                self.takeback_asked = True
                try:
                    self.api.takeback(self.game_id, False)
                except Exception as e:
                    log.info("game %s: could not decline the takeback: %s", self.game_id, e)
                self.talker.comment(self, "takeback", urgent=True)
        else:
            self.takeback_asked = False

    def _on_chat(self, ev: Dict[str, Any]) -> None:
        if ev.get("room") != "player":
            return                                    # spectators don't get answers
        user = str(ev.get("username") or "")
        text = str(ev.get("text") or "").strip()
        if not text or user.lower() in ((self.api.username or "").lower(), "lichess"):
            return                                    # Trident's own lines and Lichess's notices
        log.info("💬 %s: %s", user, text[:200])
        self.talker.opponent_chat(self, user, text)

    def _on_gone(self, ev: Dict[str, Any]) -> None:
        if ev.get("gone") and ev.get("claimWinInSeconds") is not None:
            self.claim_at = time.monotonic() + float(ev.get("claimWinInSeconds") or 0) + 1.0
        elif not ev.get("gone"):
            self.claim_at = None

    def _game_over(self, state: Dict[str, Any]) -> None:
        with self._lock:
            if self.ended:
                return
            self.ended = True
        status = self.status
        winner = str(state.get("winner") or "").lower()
        mine = "white" if self.my_color == chess.WHITE else "black"
        if status in ("aborted", "noStart"):
            self.result, category = "aborted", "aborted"
        elif winner == mine:
            self.result = "win"
            category = {"resign": "win_resign", "outoftime": "win_timeout"}.get(status, "win")
        elif winner:
            self.result, category = "loss", "loss"
        else:
            self.result, category = "draw", "draw"
        log.info("game %s over: %s (%s) vs %s", self.game_id, self.result, status, self.opponent)
        self.bot.remember_opponent(self.opponent)
        self.talker.comment(self, category, urgent=True)
        self.stop_evt.set()

    def _abort(self, why: str) -> None:
        log.warning("game %s: aborting (%s)", self.game_id, why)
        try:
            self.api.abort(self.game_id)
        except Exception:
            pass
        self.stop_evt.set()

    # -- Trident's move -----------------------------------------------------------------------
    def _maybe_move(self) -> None:
        if self.ended or self.stop_evt.is_set() or self.status != "started":
            return
        if self.board.turn != self.my_color or self.board.is_game_over():
            return
        if self._key == self.moves_text:
            return
        self._key = self.moves_text
        board = self.board.copy()
        mine = 0 if self.my_color == chess.WHITE else 1
        my_ms, their_ms = self.clocks[mine], self.clocks[1 - mine]
        if self.slow:
            think = self.cfg.correspondence_move_time
        else:
            think = allocate_time(my_ms, self.inc_ms, self.cfg.max_move_time, self.cfg.min_move_time,
                                  len(board.move_stack), endgame=is_endgame(board))
        if self.python_variant:
            # The book answers the opening instantly; the search is python-chess, which
            # stays slow, but the transposition table earns real depth for a few seconds.
            think = min(think, 6.0 if self.slow else 4.0)
        started = time.monotonic()
        if self.python_variant:
            try:
                found = variants.choose_move(board, think, rng=self.rng)
            except Exception as e:
                log.warning("game %s: variant search failed: %s", self.game_id, e, exc_info=True)
                self._key = None
                return
            move = found["move"]
            info = variants.info_for_talk(int(found["score"]), int(found["depth"]))
        else:
            try:
                result = self._ensure_engine().play(self.engine_board(), chess.engine.Limit(time=think),
                                                    info=chess.engine.INFO_SCORE)
            except Exception as e:
                log.warning("game %s: engine failed: %s", self.game_id, e)
                self._close_engine()                  # a fresh engine process next time
                self._key = None
                return
            if self.slow:
                self._close_engine()                  # days between moves: don't keep it (and its hash) running
            found = result.move
            move = chess.Move(found.from_square, found.to_square, found.promotion) if found else None
            info = result.info or {}
        if move is None or move not in board.legal_moves:
            log.warning("game %s: no legal move from the search (%s)", self.game_id, move)
            self._key = None
            return
        san = board.san(move)
        try:
            self.api.move(self.game_id, move.uci())
        except Exception as e:
            log.warning("game %s: move %s refused: %s", self.game_id, move.uci(), e)
            self._key = None
            return
        their = self.sans[-1] if self.sans else ""
        # Chess960 castling moves end on the castling rook's own square; that is not a capture.
        captured = None if board.is_castling(move) else board.piece_at(move.to_square)
        if captured is None and board.is_en_passant(move):
            captured = chess.Piece(chess.PAWN, not self.my_color)
        castle = board.is_castling(move)
        board.push(move)
        self.board = board
        self.sans = self.sans + [san]
        self.moves_text = " ".join(m.uci() for m in board.move_stack)
        self.their_turn_since = time.monotonic()
        self.idle_level = 0
        self._talk_after(move, san, their, captured, castle, info, my_ms, their_ms,
                         time.monotonic() - started)

    def _talk_after(self, move: chess.Move, san: str, their: str, captured: Optional[chess.Piece],
                    castle: bool, info: Dict[str, Any], my_ms: int, their_ms: int,
                    elapsed: float = 0.0) -> None:
        cp = mate_for = None
        score = (info or {}).get("score")
        if score is not None:
            pov = score.pov(self.my_color)
            mate_for = pov.mate()
            cp = pov.score(mate_score=MATE_CP)
        swing = None
        if (cp is not None and mate_for is None and self.expected_cp is not None
                and abs(self.expected_cp) < MATE_CP // 2):
            swing = cp - self.expected_cp             # how much better or worse their move was than expected
        if cp is not None:
            self.expected_cp = cp
        timed = self.initial_ms >= 60000
        ctx = {"ply": len(self.board.move_stack), "cp": cp, "mate_for": mate_for, "swing": swing,
               "check": self.board.is_check(), "capture": captured is not None, "castle": castle,
               "promotion": move.promotion is not None, "endgame": is_endgame(self.board),
               "opp_low": timed and 0 < their_ms < LOW_TIME_MS, "self_low": timed and 0 < my_ms < LOW_TIME_MS}
        category, urgent = choose_category(ctx, self.flags, self.rng)
        depth = info.get("depth")
        log.info("game %s: Trident plays %s (%s, %s, %.1fs)", self.game_id, san,
                 f"mate in {mate_for}" if mate_for else f"eval {cp}" if cp is not None else "no eval",
                 f"d{depth}" if depth else "no depth", elapsed)
        self.talker.comment(self, category, urgent=urgent, move=san, their=their,
                            piece=NAMES.get(captured.piece_type, "") if captured else "",
                            promo=NAMES.get(move.promotion, "") if move.promotion else "",
                            mate=abs(mate_for) if mate_for else "")

    # -- waiting for the opponent -------------------------------------------------------------
    def _watch(self) -> None:
        while not self.stop_evt.wait(1.0):
            if self.ended:
                return
            now = time.monotonic()
            if self.claim_at is not None and now >= self.claim_at:
                self.claim_at = None
                try:
                    self.api.claim_victory(self.game_id)
                    self.talker.comment(self, "opp_left", urgent=True)
                except Exception as e:
                    log.info("game %s: could not claim the win: %s", self.game_id, e)
            if self.status != "started" or self.board.turn == self.my_color:
                continue
            waited = now - self.their_turn_since
            if self.slow:
                # Correspondence: their reply may take days. Disconnect after a while; the bot checks
                # back regularly and reconnects when it's Trident's turn again.
                if waited >= self.cfg.correspondence_linger:
                    log.info("game %s: waiting for %s's move; checking back later", self.game_id, self.opponent)
                    self.stop_evt.set()
                    close = getattr(self.api, "close_stream_for", None)
                    if close is not None:
                        close(self.stop_evt)              # end the waiting read now, not at its timeout
                    return
                continue
            if len(self.board.move_stack) < 2:        # they haven't made their first move yet
                if waited >= 12 and self.idle_level == 0:
                    self.idle_level = 1
                    self.talker.comment(self, "idle_first", urgent=True)
                continue
            if self.initial_ms < 180000:
                continue
            for level, (after, category) in enumerate(IDLE, start=1):
                if waited >= after and self.idle_level < level:
                    self.idle_level = level
                    self.talker.comment(self, category, urgent=True)
                    break

    # -- for the AI's replies -----------------------------------------------------------------
    def state_text(self) -> str:
        b, me = self.board, self.my_color
        diff = sum(v * (len(b.pieces(p, me)) - len(b.pieces(p, not me))) for p, v in VALUES.items())
        lead = ("material is even" if diff == 0 else
                f"you are up {diff} points of material" if diff > 0 else
                f"you are down {-diff} points of material")
        side = "white" if me == chess.WHITE else "black"
        if self.ended:
            turn = f"the game is over ({self.result})"
        else:
            turn = "your move" if b.turn == me else "their move"
        check = ", someone is in check" if b.is_check() else ""
        return f"you are {side}, move {b.fullmove_number}, {lead}, {turn}, last move {self.sans[-1] if self.sans else 'none'}{check}"

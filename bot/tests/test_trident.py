"""Tests for Trident. No Lichess account, network or AI key needed; the last test uses the real engine."""

import json
import random
import string
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chess  # noqa: E402

from trident_bot import lines as L  # noqa: E402
from trident_bot.bot import TridentBot  # noqa: E402
from trident_bot.config import Config, contempt_for_rating, parse_engine_options  # noqa: E402
from trident_bot.game import GameSession, allocate_time, choose_category  # noqa: E402
from trident_bot.talk import RateLimiter, TalkState, Talker, clean_reply, tidy  # noqa: E402
from trident_bot import variants  # noqa: E402
from trident_bot.wordfilter import flagged, is_clean  # noqa: E402

ENGINE = Path(__file__).resolve().parents[2] / "engine" / "trident"
if not ENGINE.is_file():  # tests can also run against a user install
    ENGINE = Path.home() / "Trident" / "trident"
SAMPLE = {"name": "A" * 20, "move": "Qxf7+", "their": "Nxe5", "piece": "knight", "promo": "queen", "mate": "12"}
USED_BY_CODE = {
    "greeting", "greeting_again", "opening", "quiet", "capture", "check", "castle", "promote", "opp_blunder",
    "opp_slip", "opp_good", "mate_found", "mate_soon", "opp_has_mate", "winning", "crushing", "losing", "endgame",
    "opp_low_time", "self_low_time", "idle_first", "idle_short", "idle_long", "idle_very_long", "draw_offer",
    "takeback", "win", "win_resign", "win_timeout", "loss", "draw", "aborted", "opp_left", "goodbye",
    "chat_reply", "reply_gl", "reply_gg", "reply_hi", "reply_ty", "reply_stockfish",
}


class FakeChat:
    def __init__(self):
        self.sent = []

    def chat(self, game_id, text, room="player"):
        self.sent.append(text)
        return True


def fake_game(opponent="Magnus"):
    return types.SimpleNamespace(game_id="g", opponent=opponent, talk=TalkState(),
                                 state_text=lambda: "you are white, move 9, material is even, their move")


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


class TestWordFilter(unittest.TestCase):
    def test_flags_what_lichess_flags(self):
        for text in ("you noob", "run!", "a nice beach", "my engine", "what a price", "you are so weak",
                     "loser", "dice", "kys", "go to hell"):
            self.assertTrue(flagged(text) or not is_clean(text), text)

    def test_lets_ordinary_words_through(self):
        for text in ("Ooh, a knight! For my treasure chest. Thank you! *bubbles*", "class passage brunch titanic",
                     "running out of time", "the shore and the sea", "a vague plan"):
            self.assertEqual(flagged(text), [], text)

    def test_no_links_and_no_harsh_words(self):
        self.assertFalse(is_clean("see lichess.org"))
        self.assertFalse(is_clean("https://example.com"))
        self.assertFalse(is_clean("damn, nice move"))


class TestLines(unittest.TestCase):
    def test_every_category_in_the_code_exists_and_none_is_unused(self):
        self.assertEqual(set(L.LINES), USED_BY_CODE)

    def test_stockfish_reply_spears_the_fish(self):
        for line in L.LINES["reply_stockfish"]:
            self.assertIn("SPEAR THE FISH", line.upper())
            self.assertIn("Blub", line)

    def test_every_line_is_short_clean_and_well_formed(self):
        seen = set()
        for category, options in L.LINES.items():
            self.assertTrue(options, category)
            for line in options:
                fields = {f for _, f, _, _ in string.Formatter().parse(line) if f}
                self.assertLessEqual(fields, set(L.PLACEHOLDERS), line)
                text = line.format(**SAMPLE)
                self.assertLessEqual(len(text), 140, line)
                self.assertTrue(is_clean(text), f"{line!r} -> {flagged(text)}")
                self.assertNotIn(line, seen, "duplicate line")
                seen.add(line)


class TestVariantSearch(unittest.TestCase):
    """The python-chess variant mover: CC0 book, depth-8 search and the atomic eval."""

    def _atomic_trap(self):
        import chess.variant
        b = chess.variant.AtomicBoard()
        for u in ("g1f3", "e7e5", "f3g5"):            # 1.Nf3 e5 2.Ng5, Black to move
            b.push(chess.Move.from_uci(u))
        return b

    @staticmethod
    def _atomic_mat(board, color):
        sq = chess.SquareSet(board.occupied_co[color])
        return sum(variants.ATOMIC_VALUES.get(board.piece_type_at(s), 0) for s in sq)

    def test_every_variant_returns_a_legal_move(self):
        for name, cls in variants.VARIANT_BOARDS.items():
            board = cls()
            r = variants.choose_move(board, 0.6, rng=random.Random(1))
            self.assertIsNotNone(r["move"], name)
            self.assertIn(r["move"], board.legal_moves, name)

    def test_root_never_plays_a_fail_low_move(self):
        """Regression: moves that fail low return a score clamped to alpha, which was
        once treated as a tie and randomly chosen — a live King of the Hill game got
        4...Nc5, hanging the d7 knight. The root must only accept exact improvements."""
        import chess.variant
        b = chess.variant.KingOfTheHillBoard()
        for san in ("Nf3", "d5", "d4", "Nf6", "c4", "Nbd7", "cxd5"):   # 4...Nc5?? is the bug
            b.push_san(san)
        r = variants.choose_move(b, 0.8, rng=random.Random(7))
        self.assertNotEqual(r["move"].uci(), "d7c5")

    def test_atomic_nuclear_trap_is_defended(self):
        """1.Nf3 e5 2.Ng5: the g5 knight can nuke the undefended f7 pawn. After Black's
        reply the nuke must not net White more than a minor piece."""
        board = self._atomic_trap()
        book = variants.book_move(board, random.Random(1))
        if book is None:
            self.skipTest("no CC0 atomic book entry for the nuclear trap")
        board.push(book)
        nuke = chess.Move(chess.G5, chess.F7)
        if nuke in board.legal_moves:
            board.push(nuke)
            white, black = self._atomic_mat(board, chess.WHITE), self._atomic_mat(board, chess.BLACK)
            self.assertLessEqual(white - black, 320, "nuclear trap still nets White material")


class TestBank(unittest.TestCase):
    """The AI-written lines recorded by tools/gen_lines.py."""

    def test_the_recorded_bank_is_big(self):
        self.assertGreaterEqual(L.BANK_SIZE, 1500)

    def test_every_category_has_recorded_lines(self):
        bank = L.load_bank()
        self.assertEqual(set(bank), set(L.CURATED))
        for category, lines in bank.items():
            self.assertGreaterEqual(len(lines), 20, category)

    def test_the_recorded_bank_replaces_the_older_hand_written_lines(self):
        bank = L.load_bank()
        for category in L.CURATED:
            self.assertEqual(L.LINES[category], bank[category], category)

    def test_hand_written_lines_are_the_fallback(self):
        self.assertEqual(L.merged(bank={}), {k: list(v) for k, v in L.CURATED.items()})

    def test_bad_bank_files_are_ignored(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bank.json"
            for text in ("not json", '{"lines": {"nope": ["x"]}}',
                         '{"lines": {"quiet": "not a list"}}', "[]"):
                path.write_text(text)
                self.assertEqual(L.load_bank(path), {}, text)


class TestChoose(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(1)

    def ctx(self, **kw):
        base = {"ply": 20, "cp": 30, "mate_for": None, "swing": 0, "check": False, "capture": False,
                "castle": False, "promotion": False, "endgame": False, "opp_low": False, "self_low": False}
        base.update(kw)
        return base

    def test_forced_mate_is_announced_once(self):
        flags = {}
        self.assertEqual(choose_category(self.ctx(mate_for=3), flags, self.rng), ("mate_found", True))
        self.assertNotEqual(choose_category(self.ctx(mate_for=2), flags, self.rng)[0], "mate_found")

    def test_opponent_moves(self):
        self.assertEqual(choose_category(self.ctx(swing=450), {}, self.rng)[0], "opp_blunder")
        self.assertEqual(choose_category(self.ctx(swing=150), {}, self.rng)[0], "opp_slip")
        self.assertEqual(choose_category(self.ctx(swing=-200), {}, self.rng)[0], "opp_good")
        self.assertEqual(choose_category(self.ctx(mate_for=-4), {}, self.rng)[0], "opp_has_mate")

    def test_own_moves(self):
        self.assertEqual(choose_category(self.ctx(check=True), {}, self.rng)[0], "check")
        self.assertEqual(choose_category(self.ctx(capture=True), {}, self.rng)[0], "capture")
        self.assertEqual(choose_category(self.ctx(castle=True), {}, self.rng)[0], "castle")
        self.assertEqual(choose_category(self.ctx(promotion=True), {}, self.rng)[0], "promote")

    def test_no_swing_judgement_in_the_first_moves(self):
        self.assertNotEqual(choose_category(self.ctx(ply=4, swing=500), {}, self.rng)[0], "opp_blunder")


class TestEngineOptions(unittest.TestCase):
    def test_parses_types(self):
        got = parse_engine_options("LowMaterialGuard=true,GambitVariety=40,NMPMinMaterial=600,Name=x")
        self.assertEqual(got, {"LowMaterialGuard": True, "GambitVariety": 40,
                               "NMPMinMaterial": 600, "Name": "x"})

    def test_false_and_spaces_and_junk(self):
        self.assertEqual(parse_engine_options(" A = false , junk , B= 7 "), {"A": False, "B": 7})

    def test_empty(self):
        self.assertEqual(parse_engine_options(""), {})
        self.assertEqual(parse_engine_options("   "), {})

    def test_config_field_round_trips_from_env(self):
        cfg = Config.load(env_file=Path("/nonexistent"), environ={
            "TRIDENT_ENGINE_OPTIONS": "LowMaterialGuard=true"})
        self.assertEqual(parse_engine_options(cfg.engine_options), {"LowMaterialGuard": True})

    def test_contempt_off_when_base_zero(self):
        self.assertEqual(contempt_for_rating(1200, 0), 0)
        self.assertEqual(contempt_for_rating(2800, 0), 0)

    def test_contempt_scales_down_with_opponent_strength(self):
        base = 30
        self.assertEqual(contempt_for_rating(1500, base), 30)   # much weaker: full press
        self.assertEqual(contempt_for_rating(2650, base), 20)   # weaker: 2/3
        self.assertEqual(contempt_for_rating(2800, base), 10)   # near equal: 1/3
        self.assertEqual(contempt_for_rating(2900, base), 0)    # equal/stronger: never press
        self.assertEqual(contempt_for_rating(3100, base), 0)
        self.assertEqual(contempt_for_rating(0, base), 30)      # unknown: style only, no Elo at stake

    def test_contempt_config_field(self):
        cfg = Config.load(env_file=Path("/nonexistent"), environ={"TRIDENT_CONTEMPT": "30"})
        self.assertEqual(cfg.contempt, 30)


class TestTime(unittest.TestCase):
    def test_never_risks_the_flag(self):
        for ms, inc in ((300000, 0), (60000, 2000), (10000, 0), (1000, 0), (300, 0)):
            t = allocate_time(ms, inc, 5.0, 0.08, 20)
            self.assertGreaterEqual(t, 0.08)
            self.assertLessEqual(t, 5.0)
            self.assertLessEqual(t, max(0.08, max(0.05, (ms - 250) / 1000) * 0.5))

    def test_low_time_spends_less_than_the_increment(self):
        # 8 s left, 2 s increment: at most 1 s, so the clock grows every move.
        self.assertLessEqual(allocate_time(8000, 2000, 5.0, 0.08, 20), 1.0)
        # No increment: fall back to the fast minimum rather than burning the clock.
        self.assertEqual(allocate_time(8000, 0, 5.0, 0.08, 20), 0.08)
        # Normal clock still uses the normal formula.
        self.assertGreater(allocate_time(60000, 2000, 5.0, 0.08, 20), 0.5)


    def test_default_ceiling_does_not_throttle_long_games(self):
        # The clock formula decides; the ceiling must not cut 10+0 and 15+2 down to bullet depth.
        self.assertGreaterEqual(Config().max_move_time, 10.0)

    def test_long_time_controls_think_longer(self):
        self.assertGreater(allocate_time(300000, 3000, 15.0, 0.08, 20), 7.0)    # 5+3
        self.assertGreater(allocate_time(600000, 0, 15.0, 0.08, 20), 10.0)      # 10+0
        self.assertGreater(allocate_time(900000, 2000, 15.0, 0.08, 20), 12.0)   # 15+2
        self.assertLess(allocate_time(60000, 0, 15.0, 0.08, 20), 2.0)           # 1+0 stays fast
        for ms in (300000, 600000, 900000):                                     # never half the clock
            self.assertLessEqual(allocate_time(ms, 0, 15.0, 0.08, 20),
                                 max(0.05, (ms - 250) / 1000) * 0.5)

    def test_endgame_thinks_longer(self):
        # Same clock and increment, but an endgame is worth more time: one wrong king-and-pawn
        # decision is unrecoverable.
        quiet = allocate_time(120000, 1000, 15.0, 0.08, 60)
        ending = allocate_time(120000, 1000, 15.0, 0.08, 60, endgame=True)
        self.assertGreater(ending, quiet)
        # The extra time still obeys the per-move flag-safety cap.
        self.assertLessEqual(ending, max(0.08, (120000 - 250) / 1000) * 0.25)

    def test_increment_games_never_flag_over_a_long_game(self):
        # Worst case: the engine uses every allotted second, and every move also costs 0.35 s of
        # network and engine handshake that Lichess charges to our clock.
        for initial_ms, inc_ms in ((30000, 1000), (60000, 1000), (120000, 1000), (120000, 2000),
                                   (180000, 2000), (300000, 3000), (600000, 5000)):
            clock = initial_ms / 1000.0
            for i in range(120):
                think = allocate_time(int(clock * 1000), inc_ms, 15.0, 0.08, 2 * i,
                                      endgame=i > 60)
                clock -= think + 0.35
                self.assertGreater(clock, 0.0,
                                   f"flagged in {initial_ms}+{inc_ms} at own move {i + 1}")
                clock += inc_ms / 1000.0


class TestLimiter(unittest.TestCase):
    def test_per_minute_and_block(self):
        now = [0.0]
        limiter = RateLimiter(2, 100, clock=lambda: now[0])
        self.assertTrue(limiter.try_acquire())
        self.assertTrue(limiter.try_acquire())
        self.assertFalse(limiter.try_acquire())
        now[0] = 61.0
        self.assertTrue(limiter.try_acquire())
        limiter.block(60.0)
        now[0] = 200.0
        self.assertTrue(limiter.try_acquire())

    def test_per_day(self):
        now = [0.0]
        limiter = RateLimiter(100, 3, clock=lambda: now[0])
        for _ in range(3):
            self.assertTrue(limiter.try_acquire())
        now[0] = 120.0
        self.assertFalse(limiter.try_acquire())


class FakeAI:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def complete(self, system, user, **kw):
        self.calls += 1
        return self.answer


class TestTalker(unittest.TestCase):
    def make(self, ai=None, **cfg):
        api = FakeChat()
        talker = Talker(Config(**cfg), api, ai, rng=random.Random(2))
        self.addCleanup(talker.close)
        return talker, api

    def test_lines_do_not_repeat_until_the_category_runs_out(self):
        talker, _ = self.make()
        game = fake_game()
        picks = [talker.pick(game, "check", SAMPLE) for _ in L.LINES["check"]]
        self.assertEqual(len(set(picks)), len(L.LINES["check"]))

    def test_gap_between_ordinary_lines_but_not_urgent_ones(self):
        talker, api = self.make(min_talk_gap=30.0)
        game = fake_game()
        self.assertIsNotNone(talker.comment(game, "quiet", move="e4"))
        self.assertIsNone(talker.comment(game, "quiet", move="e5"))
        self.assertIsNotNone(talker.comment(game, "mate_found", urgent=True, mate=2))
        self.assertTrue(wait_for(lambda: len(api.sent) == 2))

    def test_quick_replies_need_no_ai(self):
        ai = FakeAI("should not be used")
        talker, _ = self.make(ai)
        expected = [line.format(name="Magnus") for line in L.LINES["reply_gl"]]
        self.assertIn(talker.answer(fake_game(), ["glhf!"]), expected)
        self.assertEqual(ai.calls, 0)

    def test_ai_reply_is_used_when_clean_and_replaced_when_not(self):
        talker, _ = self.make(FakeAI('Trident: "Blub. Your knight looks lonely out there."'), ai_chat=True)
        self.assertEqual(talker.answer(fake_game(), ["your bot is bad lol"]), "Blub. Your knight looks lonely out there.")
        talker, _ = self.make(FakeAI("lol you noob"), ai_chat=True)
        self.assertIn(talker.answer(fake_game(), ["your bot is bad lol"]), L.LINES["chat_reply"])

    def test_chat_is_answered_instantly_from_the_recorded_bank(self):
        class Explodes:
            def complete(self, *a, **kw):
                raise AssertionError("the AI must not be called mid-game")

        talker, _ = self.make(Explodes())            # ai_chat defaults to off
        for message in ("your bot is bad lol", "what is your favourite opening?", "hurry up"):
            self.assertIn(talker.answer(fake_game(), [message]), L.LINES["chat_reply"])

    def test_a_burst_of_messages_gets_one_answer(self):
        ai = FakeAI("Blub. So many words, so little time.")
        talker, api = self.make(ai)
        game = fake_game()
        for text in ("hey", "are you there", "hello??"):
            talker.opponent_chat(game, "Magnus", text)
        self.assertTrue(wait_for(lambda: api.sent))
        time.sleep(1.5)
        self.assertEqual(len(api.sent), 1)

    def test_cleaning(self):
        self.assertEqual(clean_reply('assistant: "Hi! https://x.io"\nmore'), "Hi!")
        self.assertLessEqual(len(tidy("word " * 60)), 140)


class QueueAPI:
    """Only what the queue touches: decline, and the streamed challenge back."""

    username = "Trident-bot"

    def __init__(self, done="accepted"):
        self.done = done
        self.accepted, self.declined, self.challenges = [], [], []
        self.sent_challenges = []

    def accept(self, challenge_id): self.accepted.append(challenge_id)
    def decline(self, challenge_id, reason="generic"): self.declined.append((challenge_id, reason))
    def abort(self, game_id): self.accepted.append("abort:" + game_id)

    def challenge_stream(self, username, form, stop, read_timeout=120.0):
        self.challenges.append((username, form))
        line = json.dumps({"done": self.done})
        return types.SimpleNamespace(iter_lines=lambda decode_unicode=True: iter([line]), close=lambda: None)


class TestChallenges(unittest.TestCase):
    def make(self, **cfg):
        bot = TridentBot(Config(lichess_token="x", **cfg))
        self.addCleanup(bot.talker.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        bot.queue_file = Path(tmp.name) / "queue.json"
        bot.queue = []
        return bot

    @staticmethod
    def ch(variant="standard", tc=None, **kw):
        base = {"id": "a", "status": "created", "variant": {"key": variant}, "rated": False,
                "timeControl": tc or {"type": "clock", "limit": 180, "increment": 0}, "challenger": {"name": "x"}}
        base.update(kw)
        return base

    def test_every_speed(self):
        bot = self.make()
        for limit in (0, 15, 30, 60, 180, 600, 1800, 10800):            # 0+1 and UltraBullet to 180 minutes
            self.assertIsNone(bot.challenge_reason(self.ch(tc={"type": "clock", "limit": limit, "increment": 1})))
        self.assertIsNone(bot.challenge_reason(self.ch(tc={"type": "correspondence", "daysPerTurn": 3})))
        self.assertIsNone(bot.challenge_reason(self.ch(tc={"type": "unlimited"})))

    def test_every_supported_variant_is_accepted(self):
        bot = self.make()
        self.assertIsNone(bot.challenge_reason(self.ch("chess960")))
        self.assertIsNone(bot.challenge_reason(self.ch("fromPosition", initialFen="4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")))
        self.assertEqual(bot.challenge_reason(self.ch("fromPosition", initialFen="not a position")), "generic")
        for variant in ("crazyhouse", "atomic", "antichess", "kingOfTheHill", "threeCheck", "horde", "racingKings"):
            self.assertIsNone(bot.challenge_reason(self.ch(variant)), variant)
        self.assertEqual(bot.challenge_reason(self.ch("nonsenseVariant")), "variant")

    def test_one_live_game_with_correspondence_alongside(self):
        bot = self.make()
        bot.sessions["live"] = types.SimpleNamespace(is_alive=lambda: True, ended=False, slow=False)
        self.assertEqual(bot.challenge_reason(self.ch()), "later")
        self.assertIsNone(bot.challenge_reason(self.ch(tc={"type": "correspondence", "daysPerTurn": 1})))
        bot.correspondence = {str(i) for i in range(10)}
        self.assertEqual(bot.challenge_reason(self.ch(tc={"type": "correspondence", "daysPerTurn": 1})), "later")

    def test_queue_owner_first_then_humans_then_bots_and_no_duplicates(self):
        bot = self.make(max_games=1, owner="markthegamer108")
        owner = self.ch(challenger={"id": "markthegamer108", "name": "markthegamer108"})
        human = self.ch(challenger={"id": "human", "name": "Human"})
        robot = self.ch(challenger={"id": "robot", "name": "Robot", "title": "BOT"})
        self.assertTrue(bot.queue_challenge(human))
        self.assertTrue(bot.queue_challenge(robot))
        self.assertTrue(bot.queue_challenge(owner))
        self.assertEqual([e["username"] for e in bot.queue], ["markthegamer108", "human", "robot"])
        self.assertTrue(bot.queue_challenge(human))               # again: moved to the front of the humans, not duplicated
        self.assertEqual([e["username"] for e in bot.queue], ["markthegamer108", "human", "robot"])

    def test_a_busy_game_queues_the_challenge_instead_of_losing_it(self):
        bot = self.make(max_games=1)
        bot.api = QueueAPI()
        bot.sessions["live"] = types.SimpleNamespace(is_alive=lambda: True, ended=False, slow=False)
        bot._challenge(self.ch(id="c1", challenger={"id": "human", "name": "Human"}))
        self.assertEqual(bot.api.declined, [("c1", "later")])
        self.assertEqual([e["username"] for e in bot.queue], ["human"])

    def test_the_challenge_back_keeps_the_players_colour_and_settings(self):
        bot = self.make()
        bot.api = QueueAPI()
        bot.live_games = lambda: 1
        self.assertTrue(bot.queue_challenge(self.ch(challenger={"id": "human", "name": "Human"},
                                                   tc={"type": "clock", "limit": 600, "increment": 5},
                                                   color="white")))
        bot._challenge_back(bot.queue[0])
        self.assertEqual(bot.api.challenges[0][0], "human")
        self.assertEqual(bot.api.challenges[0][1], {"rated": "false", "color": "black", "variant": "standard",
                                                    "clock.limit": "600", "clock.increment": "5"})

    def test_a_rate_limited_challenge_pauses_all_challenges(self):
        from unittest import mock
        from trident_bot.lichess import LichessError
        bot = self.make()
        bot.api = mock.Mock()
        bot.api.challenge_stream.side_effect = LichessError(429, '{"error":"Too many requests."}')
        self.assertEqual(bot._hold_challenge("x", {"clock.limit": "180"}, 1.0, "test"), "")
        self.assertGreater(bot.challenge_blocked_until, time.monotonic())
        self.assertEqual(bot._maybe_challenge_random_bot(), "blocked")

    def test_a_daily_bot_limit_is_respected(self):
        from unittest import mock
        from trident_bot.lichess import LichessError
        bot = self.make()
        bot.api = mock.Mock()
        bot.api.challenge_stream.side_effect = LichessError(
            429, '{"error":"100 games","ratelimit":{"seconds":3600}}')
        bot._hold_challenge("x", {"clock.limit": "180"}, 1.0, "test")
        self.assertGreaterEqual(bot.challenge_blocked_until - time.monotonic(), 3000)

    def test_a_rate_limited_challenge_back_keeps_the_player_queued(self):
        from unittest import mock
        from trident_bot.lichess import LichessError
        bot = self.make()
        bot.api = mock.Mock()
        bot.api.challenge_stream.side_effect = LichessError(429, "{}")
        ch = self.ch(challenger={"id": "human", "name": "Human"})
        bot.queue_challenge(ch)
        entry = bot.queue[0]
        bot._challenge_back(entry)
        self.assertEqual(bot.queue[0], entry)

    def test_forms_for_every_time_control(self):
        bot = self.make()
        base = {"rated": True, "color": "random", "variant": "standard"}
        self.assertEqual(bot._challenge_form({**base, "timeControl": {"type": "correspondence", "daysPerTurn": 3}}),
                         {"rated": "true", "color": "random", "variant": "standard", "days": "3"})
        self.assertEqual(bot._challenge_form({**base, "timeControl": {"type": "unlimited"}}),
                         {"rated": "true", "color": "random", "variant": "standard"})
        fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
        form = bot._challenge_form({**base, "variant": "fromPosition", "fen": fen,
                                    "timeControl": {"type": "clock", "limit": 300, "increment": 0}})
        self.assertEqual(form["fen"], fen)
        self.assertEqual(bot._challenge_form({"timeControl": {"type": "weird"}}), None)

    def test_while_one_is_waiting_new_challenges_join_the_queue(self):
        bot = self.make(max_games=1)
        bot.queue = [{"username": "first"}]
        self.assertEqual(bot.challenge_reason(self.ch()), "later")
        bot.queue = []
        bot.challenge_lock.acquire()
        try:
            self.assertEqual(bot.challenge_reason(self.ch()), "later")
        finally:
            bot.challenge_lock.release()

    def test_our_own_outgoing_challenge_is_not_treated_as_incoming(self):
        bot = self.make(max_games=1)
        bot.api = QueueAPI()
        bot._challenge(self.ch(id="mine", challenger={"id": "trident-bot", "name": "Trident-bot"}))
        bot._challenge(self.ch(id="out", direction="out", challenger={"id": "someone"}))
        self.assertEqual(bot.queue, [])
        self.assertEqual(bot.api.declined, [])
        self.assertEqual(bot.api.accepted, [])

    def test_a_second_live_game_is_aborted(self):
        bot = self.make(max_games=1)
        bot.api = QueueAPI()
        bot.sessions["live"] = types.SimpleNamespace(is_alive=lambda: True, ended=False, slow=False)
        bot._start_game("second", {})
        self.assertIn("abort:second", bot.api.accepted)

    def test_restart_rejoins_live_games_even_on_the_opponents_move(self):
        # A deploy or crash must not leave a fast game unattended while it is the opponent's
        # turn: the session is joined now and answers the moment the turn arrives.
        bot = self.make()
        started = []
        bot._start_game = lambda game_id, info: started.append(game_id)
        bot.api.playing = lambda: [
            {"gameId": "live-opp", "speed": "blitz", "isMyTurn": False},
            {"gameId": "live-mine", "speed": "blitz", "isMyTurn": True},
            {"gameId": "corr-opp", "speed": "correspondence", "isMyTurn": False},
        ]
        bot.check_in()
        self.assertEqual(started, ["live-opp", "live-mine"])
        self.assertEqual(bot.correspondence, {"corr-opp"})

    def test_settings_still_apply(self):
        self.assertEqual(self.make(min_initial=30).challenge_reason(self.ch(tc={"type": "clock", "limit": 15})), "tooFast")
        self.assertEqual(self.make(accept_correspondence=False).challenge_reason(
            self.ch(tc={"type": "unlimited"})), "timeControl")
        self.assertEqual(self.make(accept_rated=False).challenge_reason(self.ch(rated=True)), "casual")
        self.assertEqual(self.make(accept_bots=False).challenge_reason(self.ch(challenger={"title": "BOT"})), "noBot")
        self.assertEqual(self.make(variants="standard").challenge_reason(self.ch("chess960")), "standard")


class FakeLichess:
    """Plays white (1. e4 2. Nf3), chats once, then resigns."""
    username = "Trident-bot"

    def __init__(self):
        self.moves, self.chats = [], []
        self.moved = threading.Event()
        self.lock = threading.Lock()

    def move(self, game_id, uci):
        with self.lock:
            self.moves.append(uci)
        self.moved.set()

    def chat(self, game_id, text, room="player"):
        self.chats.append(text)
        return True

    def resign(self, game_id): pass
    def abort(self, game_id): pass
    def takeback(self, game_id, accept): pass
    def claim_victory(self, game_id): pass

    def _wait_move(self, n):
        end = time.time() + 15
        while time.time() < end and len(self.moves) < n:
            time.sleep(0.02)
        return self.moves[n - 1]

    def stream_game(self, game_id, stop):
        state = {"type": "gameState", "wtime": 180000, "btime": 180000, "winc": 0, "binc": 0, "status": "started"}
        yield {"type": "gameFull", "id": game_id, "variant": {"key": "standard"}, "speed": "blitz",
               "white": {"id": "magnus", "name": "Magnus", "rating": 2100},
               "black": {"id": "trident-bot", "name": "Trident-bot", "title": "BOT"},
               "initialFen": "startpos", "clock": {"initial": 180000, "increment": 0}, "state": {**state, "moves": ""}}
        yield {**state, "moves": "e2e4"}
        yield {"type": "chatLine", "room": "player", "username": "Magnus", "text": "you're going down, fishy"}
        first = self._wait_move(1)
        yield {**state, "moves": f"e2e4 {first}"}
        yield {**state, "moves": f"e2e4 {first} g1f3"}
        second = self._wait_move(2)
        time.sleep(1.5)                                 # time for the chat reply
        yield {**state, "moves": f"e2e4 {first} g1f3 {second}", "status": "resign", "winner": "black"}


class RandomAPI(QueueAPI):
    def __init__(self, bots, done="accepted"):
        super().__init__(done)
        self.bots = bots

    def online_bots(self, nb=100):
        return self.bots


class TestMultiGame(unittest.TestCase):
    def make(self, **cfg):
        bot = TridentBot(Config(lichess_token="x", **cfg))
        self.addCleanup(bot.talker.close)
        bot.queue = []
        return bot

    @staticmethod
    def ch(**kw):
        base = {"id": "m", "status": "created", "variant": {"key": "standard"}, "rated": False,
                "timeControl": {"type": "clock", "limit": 300, "increment": 0},
                "challenger": {"name": "human", "id": "human"}}
        base.update(kw)
        return base

    def test_accepts_until_max_then_queues(self):
        bot = self.make(max_games=5, min_games=3)
        for live in range(5):
            bot.live_games = lambda n=live: n
            self.assertIsNone(bot.challenge_reason(self.ch()), f"live={live}")
        bot.live_games = lambda: 5
        self.assertEqual(bot.challenge_reason(self.ch()), "later")

    def test_does_not_jump_ahead_of_waiting_humans(self):
        bot = self.make(max_games=5, min_games=3)
        bot.live_games = lambda: 3               # two free slots
        bot.queue = [{"username": "a"}, {"username": "b"}]
        self.assertEqual(bot.challenge_reason(self.ch()), "later")   # they were here first
        bot.live_games = lambda: 2               # three free slots
        self.assertIsNone(bot.challenge_reason(self.ch()))

    def test_bot_fill_respects_the_floor_and_waiting_humans(self):
        bot = self.make(max_games=5, min_games=3)
        bot.queue = [{"username": "a"}]
        bot.live_games = lambda: 1               # below the floor: keep filling with bots
        self.assertTrue(bot._can_seek_bot())
        bot.live_games = lambda: 3               # a slot may still go to the bot (3+1 < 5)
        self.assertTrue(bot._can_seek_bot())
        bot.live_games = lambda: 4               # leave the last slot for the waiting human
        self.assertFalse(bot._can_seek_bot())
        bot.queue = []
        self.assertTrue(bot._can_seek_bot())

    def test_open_slot_leaves_room_for_waiters(self):
        bot = self.make(max_games=3, min_games=1)
        bot.live_games = lambda: 2
        bot.queue = [{"username": "a"}]
        self.assertFalse(bot._has_open_slot())
        bot.live_games = lambda: 1
        self.assertTrue(bot._has_open_slot())
        bot.live_games = lambda: 3
        self.assertFalse(bot._has_open_slot())

    def test_a_game_at_capacity_is_aborted(self):
        bot = self.make(max_games=2)
        bot.api = QueueAPI()
        bot.live_games = lambda: 2
        bot._start_game("third", {})
        self.assertIn("abort:third", bot.api.accepted)


class TestRandomBots(unittest.TestCase):
    def make(self, **cfg):
        bot = TridentBot(Config(lichess_token="x", **cfg))
        self.addCleanup(bot.talker.close)
        bot.rng = random.Random(5)
        bot.live_games = lambda: 1                  # skip the wait for the gameStart event in these tests
        return bot

    def test_picks_an_online_bot_and_never_itself_or_a_recent_decliner(self):
        bot = self.make()
        bots = [{"id": "Trident-bot", "title": "BOT"}, {"id": "human", "title": None},
                {"id": "skip", "title": "BOT"}, {"id": "good", "title": "BOT"}]
        bot.bot_skip = {"skip": time.time() + 60}
        self.assertEqual(bot._pick_bot(bots)["id"], "good")

    def test_random_challenge_is_a_casual_standard_clock(self):
        bot = self.make()
        form = bot._random_bot_form()
        self.assertEqual(form["variant"], "standard")
        self.assertEqual(form["rated"], "false")
        self.assertEqual(form["color"], "random")
        self.assertIn(int(form["clock.limit"]), (300, 600, 180))

    def test_challenges_a_random_bot_and_accepts(self):
        bot = self.make()
        bot.api = RandomAPI([{"id": "good", "username": "good", "title": "BOT"}])
        bot._challenge_random_bot()
        self.assertEqual(bot.api.challenges[0][0], "good")
        self.assertNotIn("good", bot.bot_skip)      # accepted: not skipped

    def test_a_declining_bot_is_skipped_for_a_while(self):
        bot = self.make()
        bot.api = RandomAPI([{"id": "shy", "username": "shy", "title": "BOT"}], done="declined")
        bot._challenge_random_bot()
        self.assertIn("shy", bot.bot_skip)
        self.assertIsNone(bot._pick_bot([{"id": "shy", "title": "BOT"}]))


class TestBotGameCap(unittest.TestCase):
    """bot_games_max keeps bot-vs-bot games from starving five engines on a small CPU."""

    def make(self, **cfg):
        bot = TridentBot(Config(lichess_token="x", **cfg))
        self.addCleanup(bot.talker.close)
        bot.queue = []
        return bot

    @staticmethod
    def ch(bot=False, **kw):
        base = {"id": "m", "status": "created", "variant": {"key": "standard"}, "rated": False,
                "timeControl": {"type": "clock", "limit": 300, "increment": 0},
                "challenger": {"name": "human", "id": "human", "title": "BOT" if bot else None}}
        base.update(kw)
        return base

    def test_bot_challenges_are_declined_at_the_cap(self):
        bot = self.make(max_games=5, min_games=3, bot_games_max=3)
        bot.live_games = lambda: 3
        bot.live_bot_games = lambda: 3
        self.assertEqual(bot.challenge_reason(self.ch(bot=True)), "later")

    def test_humans_still_fill_the_free_slots_past_the_cap(self):
        bot = self.make(max_games=5, min_games=3, bot_games_max=3)
        bot.live_games = lambda: 3
        bot.live_bot_games = lambda: 3
        self.assertIsNone(bot.challenge_reason(self.ch(bot=False)))

    def test_the_floor_overrides_the_cap(self):
        bot = self.make(max_games=5, min_games=3, bot_games_max=3)
        bot.live_games = lambda: 2                  # below the floor: keep playing bots
        bot.live_bot_games = lambda: 2
        self.assertFalse(bot._bot_cap_reached())
        self.assertIsNone(bot.challenge_reason(self.ch(bot=True)))

    def test_no_cap_by_default(self):
        bot = self.make(max_games=5, min_games=3)
        bot.live_games = lambda: 5
        bot.live_bot_games = lambda: 5
        self.assertFalse(bot._bot_cap_reached())

    def test_seeking_another_bot_stops_at_the_cap(self):
        bot = self.make(max_games=5, min_games=3, bot_games_max=3)
        bot.live_games = lambda: 3
        bot.live_bot_games = lambda: 3
        self.assertFalse(bot._can_seek_bot())


class TestLichessRequests(unittest.TestCase):
    def test_challenge_stream_accepts_json_not_ndjson(self):
        from unittest import mock
        from trident_bot.lichess import Lichess
        api = Lichess("token")
        response = mock.Mock(status_code=200)
        response.iter_lines.return_value = []
        with mock.patch("trident_bot.lichess.requests.post", return_value=response) as post:
            api.challenge_stream("opponent", {"clock.limit": "180"}, threading.Event(), read_timeout=0.1)
        headers = post.call_args.kwargs["headers"]
        self.assertEqual(headers["Accept"], "application/json")


@unittest.skipUnless(ENGINE.is_file(), "Trident engine not installed")
class TestGame(unittest.TestCase):
    def test_a_whole_game(self):
        api = FakeLichess()
        cfg = Config(max_move_time=0.3, min_talk_gap=0.0)
        talker = Talker(cfg, api, FakeAI("Blub. Going down? I live down there."), rng=random.Random(3))
        self.addCleanup(talker.close)
        done = threading.Event()
        bot = types.SimpleNamespace(api=api, cfg=cfg, talker=talker, engine_path=ENGINE,
                                    met_recently=lambda name: False, remember_opponent=lambda name: None,
                                    game_done=lambda session: done.set())
        session = GameSession(bot, "g1", {"color": "black"})
        session.start()
        self.assertTrue(done.wait(30), "the game did not finish")
        board = chess.Board()
        for uci in ["e2e4", api.moves[0], "g1f3", api.moves[1]]:
            move = chess.Move.from_uci(uci)
            self.assertIn(move, board.legal_moves)
            board.push(move)
        self.assertTrue(wait_for(lambda: any(c in api.chats for c in
                                             [l.format(name="Magnus") for l in L.LINES["win_resign"]])))
        greetings = [l.format(name="Magnus") for l in L.LINES["greeting"]]
        self.assertIn(api.chats[0], greetings)                       # hello first
        self.assertTrue(any(c in L.LINES["chat_reply"] for c in api.chats))   # answered the chat
        self.assertGreaterEqual(len(api.chats), 5)                   # + a line after each of its 2 moves + GG
        self.assertEqual(session.result, "win")


def fake_bot(api, cfg):
    talker = Talker(cfg, api, rng=random.Random(4))
    return types.SimpleNamespace(api=api, cfg=cfg, talker=talker, engine_path=ENGINE,
                                 met_recently=lambda name: False, remember_opponent=lambda name: None,
                                 game_done=lambda session: None)


@unittest.skipUnless(ENGINE.is_file(), "Trident engine not installed")
class TestOtherGames(unittest.TestCase):
    def session(self, cfg, info=None):
        api = FakeLichess()
        bot = fake_bot(api, cfg)
        self.addCleanup(bot.talker.close)
        s = GameSession(bot, "g", info or {})
        self.addCleanup(s._close_engine)
        return api, s

    STD_960_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

    def test_chess960(self):
        api, s = self.session(Config(max_move_time=0.2))
        s.variant, s.chess960, s.my_color = "chess960", True, chess.BLACK
        s.initial_fen = self.STD_960_FEN
        s.clocks, s.initial_ms = (60000, 60000), 60000
        moves = "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 e1h1"         # white castles the Chess960 way: king takes rook
        s._rebuild(moves)
        self.assertEqual(s.board.piece_at(chess.G1), chess.Piece(chess.KING, chess.WHITE))
        self.assertEqual(s.board.piece_at(chess.F1), chess.Piece(chess.ROOK, chess.WHITE))
        s._maybe_move()
        self.assertEqual(len(api.moves), 1)
        board = s.new_board()
        for uci in moves.split():
            board.push(board.parse_uci(uci))
        self.assertIn(chess.Move.from_uci(api.moves[0]), board.legal_moves)

    def test_chess960_engine_runs_in_960_mode(self):
        # UCI_Chess960 is auto-managed by python-chess: configure() on it raises
        # EngineError, and it is synced per position instead. A search on a
        # chess960 board must leave the protocol in 960 mode.
        api, s = self.session(Config(max_move_time=0.2))
        s.variant, s.chess960, s.my_color = "chess960", True, chess.BLACK
        s.initial_fen = self.STD_960_FEN
        s.clocks, s.initial_ms = (60000, 60000), 60000
        s._rebuild("")
        s._ensure_engine()                     # the old configure-based 960 code raised EngineError here
        s.engine.play(s.engine_board(), chess.engine.Limit(time=0.2))
        val = s.engine.protocol.config.get("UCI_Chess960")
        self.assertIs(val, True, f"a Chess960 game must run the engine in 960 mode, got {val!r}")

    def test_standard_engine_stays_in_std_mode(self):
        api, s = self.session(Config(max_move_time=0.2))
        s.variant, s.my_color = "standard", chess.BLACK
        s.clocks, s.initial_ms = (60000, 60000), 60000
        s._rebuild("")
        s._ensure_engine()
        s.engine.play(s.engine_board(), chess.engine.Limit(time=0.2))
        val = s.engine.protocol.config.get("UCI_Chess960")
        self.assertNotEqual(val, True, f"a standard game must not enable 960 mode, got {val!r}")

    def test_from_position(self):
        api, s = self.session(Config(max_move_time=0.2))
        s.variant, s.my_color = "fromPosition", chess.WHITE
        s.initial_fen = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"     # back-rank mate in one
        s.clocks, s.initial_ms = (60000, 60000), 60000
        s._rebuild("")
        s._maybe_move()
        self.assertEqual(api.moves, ["d1d8"])

    def test_correspondence_thinks_frees_the_engine_and_lets_go(self):
        cfg = Config(correspondence_move_time=0.3, correspondence_linger=1.0)
        api, s = self.session(cfg, {"speed": "correspondence"})
        self.assertTrue(s.slow)
        s._rebuild("e2e4")
        s.my_color = chess.BLACK
        started = time.monotonic()
        s._maybe_move()
        self.assertEqual(len(api.moves), 1)
        self.assertGreaterEqual(time.monotonic() - started, 0.25)    # used the correspondence think time
        self.assertIsNone(s.engine)                                  # engine closed between moves
        watcher = threading.Thread(target=s._watch, daemon=True)
        watcher.start()
        self.assertTrue(s.stop_evt.wait(5.0), "should disconnect while waiting for the reply")



class OpenAPI:
    """Records public challenges; cancel is tracked separately."""
    def __init__(self, accept_first=False):
        self.created = []
        self.cancelled = []
        self.accept_first = accept_first

    def create_open_challenge(self, form):
        self.created.append(dict(form))
        return {"id": f"open{len(self.created)}", "url": "https://lichess.org/challenge/open1"}

    def cancel_challenge(self, challenge_id):
        if challenge_id not in self.cancelled:
            self.cancelled.append(challenge_id)


class TestOpenChallenge(unittest.TestCase):
    def make(self, **cfg):
        bot = TridentBot(Config(lichess_token="x", **cfg))
        self.addCleanup(bot.talker.close)
        bot.api = OpenAPI()
        bot.rng = random.Random(1)
        bot.live_games = lambda: 0
        with bot.queue_lock:                                # never read the real queue.json
            bot.queue = []
        return bot

    def test_posts_one_casual_standard_clock_with_a_name(self):
        bot = self.make(open_challenge_times="180+2")
        bot._refresh_open_challenge()
        self.assertEqual(len(bot.api.created), 1)
        form = bot.api.created[0]
        self.assertEqual(form["clock.limit"], "180")
        self.assertEqual(form["clock.increment"], "2")
        self.assertEqual(form["rated"], "false")
        self.assertEqual(form["variant"], "standard")
        self.assertTrue(form["name"])
        self.assertEqual(bot.open_challenge_id, "open1")

    def test_the_posted_one_is_kept_while_fresh(self):
        bot = self.make()
        bot._refresh_open_challenge()
        bot._refresh_open_challenge()
        bot._refresh_open_challenge()
        self.assertEqual(len(bot.api.created), 1)
        self.assertEqual(bot.api.cancelled, [])

    def test_a_stale_one_is_cancelled_and_replaced(self):
        bot = self.make(open_challenge_hold=0.0)            # always stale
        bot._refresh_open_challenge()
        bot._refresh_open_challenge()
        self.assertEqual(len(bot.api.created), 2)
        self.assertEqual(bot.api.cancelled, ["open1"])
        self.assertEqual(bot.open_challenge_id, "open2")

    def test_nothing_is_posted_while_playing_or_while_someone_waits(self):
        bot = self.make()
        bot.live_games = lambda: 1                          # one live game fills the only slot
        bot._refresh_open_challenge()
        self.assertEqual(bot.api.created, [])
        bot.live_games = lambda: 0
        bot.queue = [{"username": "waiter"}]
        bot._refresh_open_challenge()
        self.assertEqual(bot.api.created, [])

    def test_a_starting_game_retires_the_public_challenge(self):
        bot = self.make()
        bot._refresh_open_challenge()
        bot._retire_open_challenge()
        self.assertIsNone(bot.open_challenge_id)
        self.assertEqual(bot.api.cancelled, ["open1"])
        bot._retire_open_challenge()                        # nothing left to do
        self.assertEqual(bot.api.cancelled, ["open1"])

    def test_the_times_are_validated_like_the_bot_ones(self):
        bot = self.make(open_challenge_times="bogus,300+0,99999+1")
        self.assertEqual(bot._open_challenge_times(), [(300, 0)])
        self.assertEqual(self.make(open_challenge_times="bogus")._open_challenge_times(), [(300, 0)])

    def test_humans_welcome_is_on_unless_training_mode(self):
        self.assertTrue(self.make().cfg.accept_humans)
        self.assertFalse(self.make(accept_humans=False).cfg.accept_humans)
        self.assertEqual(self.make(accept_humans=True).challenge_reason(
            {"id": "h", "status": "created", "variant": {"key": "standard"}, "rated": False,
             "timeControl": {"type": "clock", "limit": 300, "increment": 0},
             "challenger": {"name": "human", "id": "human"}}), None)


if __name__ == "__main__":
    unittest.main()

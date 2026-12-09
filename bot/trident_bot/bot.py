"""Trident on Lichess: accepts every game played with standard chess rules - every speed from UltraBullet
to classical, correspondence and unlimited, From Position and Chess960 - and plays them."""

from __future__ import annotations

import io
import json
import logging
import os
import random
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import chess
import chess.pgn

from .config import ROOT, Config
from .game import SUPPORTED_VARIANTS, GameSession
from .variants import VARIANT_BOARDS
from .lichess import Lichess, LichessAuthError, LichessError
from .lines import BANK_SIZE
from .talk import Nemotron, RateLimiter, Talker

log = logging.getLogger("trident")
RECENT = 3 * 3600.0                      # an opponent seen this recently gets "welcome back"
EXIT_CONFIG = 2                          # bad token / not a BOT / no engine: restarting won't help
GAMES_DIR = ROOT / "games"               # every finished game, for later analysis
GAMES_PGN = GAMES_DIR / "trident-games.pgn"
GAMES_INDEX = GAMES_DIR / "index.jsonl"


def has_avx2() -> bool:
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("flags"):
                    return "avx2" in line.split()
    except OSError:
        pass
    return True


def resolve_engine(setting: str) -> Path:
    """The engine binary: the setting, else ./engine/trident, else ~/Trident/trident. On a CPU without
    AVX2, trident-compat from the same folder is used instead of trident."""
    candidates = [Path(setting).expanduser()] if setting else [ROOT / "engine" / "trident",
                                                                Path.home() / "Trident" / "trident"]
    for path in candidates:
        if path.is_file():
            if path.name == "trident" and not has_avx2() and path.with_name("trident-compat").is_file():
                return path.with_name("trident-compat")
            return path
    return candidates[0]


def playable_fen(fen: Optional[str]) -> bool:
    if not fen or fen == "startpos":
        return True
    try:
        board = chess.Board(fen)
    except ValueError:
        return False
    return board.is_valid() and not board.is_game_over()


class TridentBot:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.api = Lichess(cfg.lichess_token, cfg.api_base)
        self.limiter = RateLimiter(cfg.llm_rpm, cfg.llm_per_day)
        self.llm = Nemotron(cfg.nvidia_api_key, cfg.nvidia_model, self.limiter) if cfg.nvidia_api_key else None
        self.talker = Talker(cfg, self.api, self.llm)
        self.engine_path = resolve_engine(cfg.engine)
        self.variants: Set[str] = {v.strip() for v in cfg.variants.split(",") if v.strip()} & SUPPORTED_VARIANTS
        self.stop_evt = threading.Event()
        self.lock = threading.RLock()
        self.sessions: Dict[str, GameSession] = {}
        self.correspondence: Set[str] = set()        # ongoing correspondence/unlimited games
        self.recent: Dict[str, float] = {}
        self.queue_file = ROOT / "queue.json"
        self.queue: List[Dict[str, Any]] = self._load_queue()
        self.queue_lock = threading.RLock()
        self.queue_event = threading.Event()
        self.challenge_lock = threading.Lock()        # one outgoing challenge at a time
        self.challenge_blocked_until = 0.0            # Lichess rate limit: pause challenges until then
        self.bot_skip: Dict[str, float] = {}          # bots that declined / didn't answer, until
        self.bot_declines: Dict[str, int] = {}        # refusals per bot, for the backoff
        self.active_opponents: Dict[str, float] = {}  # bots already challenged/playing, until
        self.pending_challenges = 0                   # outgoing challenges not yet accepted/declined
        self.challenge_event = threading.Event()      # wakes the bot-challenger when a game ends
        self.open_challenge_id: Optional[str] = None  # standing public challenge, if any
        self.open_challenge_at = 0.0                  # when it was posted
        self.prefer = [s.strip().lower() for s in cfg.bot_prefer.split(",") if s.strip()]
        self.rng = random.Random()
        self.games_lock = threading.RLock()
        self.logged_games = self._load_logged_games()

    # -- opponents ----------------------------------------------------------------------------
    def met_recently(self, name: str) -> bool:
        return time.time() - self.recent.get(name.lower(), 0.0) < RECENT

    def remember_opponent(self, name: str) -> None:
        self.recent[name.lower()] = time.time()

    def live_games(self) -> int:
        with self.lock:
            return sum(1 for s in self.sessions.values() if s.is_alive() and not s.ended and not s.slow)

    def live_bot_games(self) -> int:
        """Live games against other bots (the ones that can be capped separately from humans)."""
        with self.lock:
            return sum(1 for s in self.sessions.values()
                       if s.is_alive() and not s.ended and not s.slow
                       and getattr(s, "opponent_is_bot", False))

    def live_variant_games(self) -> int:
        """Live games on the in-process python search (they share the interpreter)."""
        with self.lock:
            return sum(1 for s in self.sessions.values()
                       if s.is_alive() and not s.ended and not s.slow
                       and getattr(s, "python_variant", False))

    def _bot_cap_reached(self) -> bool:
        """True when accepting another bot game would overrun bot_games_max.

        Humans are never capped by this: they may still fill up to max_games. The floor
        (min_games) overrides the cap so the bot does not sit idle on a quiet server."""
        return (self.cfg.bot_games_max > 0
                and self.live_games() >= self.cfg.min_games
                and self.live_bot_games() + self.pending_challenges >= self.cfg.bot_games_max)

    @staticmethod
    def _challenger_is_bot(ch: Dict[str, Any]) -> bool:
        return str((ch.get("challenger") or {}).get("title") or "").upper() == "BOT"

    # -- game log -----------------------------------------------------------------------------
    def _load_logged_games(self) -> Set[str]:
        ids: Set[str] = set()
        try:
            for line in GAMES_INDEX.read_text(encoding="utf-8").splitlines():
                try:
                    gid = str(json.loads(line).get("id") or "")
                except ValueError:
                    continue
                if gid:
                    ids.add(gid)
        except OSError:
            pass
        return ids

    def _game_meta(self, game_id: str, pgn: str) -> Dict[str, Any]:
        game = chess.pgn.read_game(io.StringIO(pgn))
        h = game.headers if game else {}
        return {
            "id": game_id,
            "date": h.get("UTCDate") or h.get("Date") or "",
            "time": h.get("UTCTime") or "",
            "event": h.get("Event") or "",
            "white": h.get("White") or "",
            "black": h.get("Black") or "",
            "white_elo": h.get("WhiteElo") or "",
            "black_elo": h.get("BlackElo") or "",
            "result": h.get("Result") or "",
            "termination": h.get("Termination") or "",
            "time_control": h.get("TimeControl") or "",
            "variant": h.get("Variant") or "Standard",
            "eco": h.get("ECO") or "",
            "opening": h.get("Opening") or "",
            "plies": len(list(game.mainline_moves())) if game else 0,
        }

    def _log_game(self, game_id: str) -> None:
        """Append one finished game to games/trident-games.pgn and its metadata to games/index.jsonl."""
        game_id = str(game_id or "")
        if not game_id:
            return
        with self.games_lock:
            if game_id in self.logged_games:
                return
            try:
                pgn = self.api.export_game(game_id)
            except Exception as e:
                log.warning("game log: could not export %s: %s", game_id, e)
                return
            if "[Event" not in pgn[:200]:
                log.warning("game log: %s returned no PGN", game_id)
                return
            try:
                GAMES_DIR.mkdir(parents=True, exist_ok=True)
                empty = not GAMES_PGN.exists() or GAMES_PGN.stat().st_size == 0
                with GAMES_PGN.open("a", encoding="utf-8") as f:
                    if not empty:
                        f.write("\n")
                    f.write(pgn.rstrip() + "\n")
                meta = self._game_meta(game_id, pgn)
                with GAMES_INDEX.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(meta, ensure_ascii=False) + "\n")
                self.logged_games.add(game_id)
                log.info("game log: %s %s vs %s %s", game_id, meta["white"], meta["black"], meta["result"])
            except OSError as e:
                log.warning("game log: could not write %s: %s", game_id, e)

    def _sync_games(self) -> None:
        """On startup, add any finished games that were played while the bot was offline."""
        try:
            games = self.api.recent_games(100)
        except Exception as e:
            log.warning("game log: could not list recent games: %s", e)
            return
        added = 0
        for g in reversed(games):                 # oldest first
            gid = str(g.get("id") or "")
            if gid and gid not in self.logged_games:
                self._log_game(gid)
                added += 1
        if added:
            log.info("game log: %d game(s) added from before the restart", added)

    # -- the queue ----------------------------------------------------------------------------
    def _load_queue(self) -> List[Dict[str, Any]]:
        try:
            entries = json.loads(self.queue_file.read_text())
        except (OSError, ValueError):
            return []
        now = time.time()
        return [e for e in entries if isinstance(e, dict) and e.get("username")
                and now - float(e.get("queued_at") or 0) < 3600][:self.cfg.queue_max]

    def _save_queue(self) -> None:
        try:
            tmp = self.queue_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.queue, indent=1) + "\n")
            os.chmod(tmp, 0o644)
            os.replace(tmp, self.queue_file)
        except OSError as e:
            log.warning("could not save the queue: %s", e)

    def queue_challenge(self, ch: Dict[str, Any]) -> bool:
        """Remember a live challenge for when the current game ends. Owner first, then humans, then bots."""
        who = ch.get("challenger") or {}
        username = str(who.get("id") or who.get("name") or "")
        tc = ch.get("timeControl") or {}
        if not username or tc.get("type") != "clock":
            return False
        entry = {"username": username, "name": str(who.get("name") or username),
                 "timeControl": tc, "rated": bool(ch.get("rated")), "color": str(ch.get("color") or "random"),
                 "variant": str((ch.get("variant") or {}).get("key") or "standard"),
                 "fen": ch.get("initialFen") or ch.get("initial_fen") or "",
                 "bot": str(who.get("title") or "").upper() == "BOT", "owner": self.is_owner(ch),
                 "queued_at": time.time()}
        with self.queue_lock:
            self.queue = [e for e in self.queue if e.get("username", "").lower() != username.lower()]
            if len(self.queue) >= self.cfg.queue_max:
                return False
            if entry["owner"]:
                at = 0
            elif not entry["bot"]:
                at = next((i for i, e in enumerate(self.queue) if e.get("bot")), len(self.queue))
            else:
                at = len(self.queue)
            self.queue.insert(at, entry)
            self._save_queue()
        self.queue_event.set()
        log.info("%s queued for %s (%d waiting)", username, tc.get("show") or f"{tc.get('limit')}s", len(self.queue))
        return True

    def _queue_worker(self) -> None:
        if self.stop_evt.wait(5.0):                  # let the event stream resume games first
            return
        while not self.stop_evt.is_set():
            self.queue_event.wait(5.0)
            self.queue_event.clear()
            if (self.stop_evt.is_set()
                    or time.monotonic() < self.challenge_blocked_until
                    or self.live_games() + self.pending_challenges >= self.cfg.max_games):
                continue
            if not self.challenge_lock.acquire(blocking=False):
                continue                             # a challenge is already being sent / held
            try:
                with self.queue_lock:
                    head = self.queue[0] if self.queue else None
                    if (head and str(head.get("variant") or "") in VARIANT_BOARDS
                            and self.cfg.variant_games_max > 0
                            and self.live_variant_games() >= self.cfg.variant_games_max):
                        continue                     # keep it queued until a variant slot frees
                    entry = self.queue.pop(0) if self.queue else None
                    if entry:
                        self._save_queue()
                if entry and entry.get("bot") and self._bot_cap_reached():
                    log.info("queue: dropping bot %s, bot game cap reached", entry.get("username"))
                    entry = None
                if entry:
                    self._challenge_back(entry)
            finally:
                self.challenge_lock.release()

    def _hold_challenge(self, username: str, form: Dict[str, str], hold: float,
                        what: str) -> str:
        """Send a challenge and hold its stream until they answer or `hold` seconds pass.
        Returns "accepted", "declined", "canceled" or "" (no answer / error)."""
        r = None
        challenge_id = ""
        done = ""
        try:
            r = self.api.challenge_stream(username, form, self.stop_evt, read_timeout=hold)
            deadline = time.monotonic() + hold
            for line in r.iter_lines(decode_unicode=True):
                if self.stop_evt.is_set() or time.monotonic() > deadline:
                    return ""
                if not line or not line.strip():
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if not challenge_id:
                    challenge_id = str(data.get("id") or (data.get("challenge") or {}).get("id") or "")
                done = str(data.get("done") or "")
                if done in ("accepted", "declined", "canceled"):
                    return done
            return ""
        except LichessAuthError:
            log.error("Lichess rejected the token while challenging %s", username)
            return ""
        except LichessError as e:
            if e.status == 429:
                wait = 300.0
                try:
                    seconds = int(((json.loads(e.body).get("ratelimit") or {}).get("seconds")) or 0)
                    if seconds > 0:
                        wait = max(60.0, min(float(seconds), 86400.0))
                except (ValueError, TypeError, AttributeError):
                    pass
                self.challenge_blocked_until = time.monotonic() + wait
                log.warning("challenge rate limit hit; pausing all challenges for %.0f s", wait)
            log.info("challenge to %s failed: %s", username, e)
            return ""
        except Exception as e:
            log.info("challenge to %s failed: %s", username, e)
            return ""
        finally:
            if r is not None:
                try:
                    r.close()
                except Exception:
                    pass
            # A timed-out challenge must not stay open: if the bot accepts it later, it can start a
            # fourth game after this slot was already given away.
            if challenge_id and done not in ("accepted", "declined", "canceled"):
                try:
                    self.api.cancel_challenge(challenge_id)
                    log.info("canceled unanswered challenge %s to %s", challenge_id, username)
                except Exception as e:
                    log.info("could not cancel challenge %s to %s: %s", challenge_id, username, e)

    def _wait_for_game(self, timeout: float = 10.0) -> None:
        end = time.monotonic() + timeout                 # the gameStart event does the rest
        while not self.stop_evt.is_set() and self.live_games() == 0 and time.monotonic() < end:
            time.sleep(0.1)

    def _challenge_back(self, entry: Dict[str, Any]) -> None:
        form = self._challenge_form(entry)
        username = entry["username"]
        if not form:
            log.info("cannot re-challenge %s: unsupported settings", username)
            return
        log.info("challenging %s back (%s)", username, form.get("clock.limit", form.get("days", "queued")))
        done = self._hold_challenge(username, form, self.cfg.queue_hold, "queued")
        if time.monotonic() < self.challenge_blocked_until:
            # Rate limited, not a refusal: keep the player's place at the front of the queue.
            with self.queue_lock:
                self.queue.insert(0, entry)
                self._save_queue()
            log.info("%s stays queued: challenge rate limit in effect", username)
            return
        if done == "accepted":
            log.info("%s accepted; game starting", username)
            self._wait_for_game()
        else:
            log.info("%s did not accept (%s); next in the queue", username, done or "no answer")

    # -- challenging other bots ---------------------------------------------------------------
    def _can_seek_bot(self) -> bool:
        """Whether an unsolicited bot game may be started right now.

        Fills up to ``max_games``. Waiting humans keep a slot: once the floor
        ``min_games`` is reached, one free slot is left for each queued challenger so a
        human never loses their turn to an unsolicited bot game.
        """
        if not self.cfg.bot_challenges:
            return False
        live = self.live_games()
        pending = self.pending_challenges
        if live + pending >= self.cfg.max_games:
            return False
        if self._bot_cap_reached():
            return False
        with self.queue_lock:
            waiting = len(self.queue)
        if waiting <= 0:
            return True
        if live < self.cfg.min_games:
            return True                         # keep the floor even while humans wait
        return live + pending + waiting < self.cfg.max_games

    def _bot_challenger_loop(self) -> None:
        if self.stop_evt.wait(self.cfg.bot_challenge_initial):
            return
        while not self.stop_evt.is_set():
            # Fill every free slot (up to max_games), leaving room for queued humans. An accepted
            # challenge starts a game, so the loop tries the next slot after a short settle time.
            while not self.stop_evt.is_set() and self._can_seek_bot():
                result = ""
                try:
                    result = self._maybe_challenge_random_bot()
                except Exception as e:
                    log.warning("random bot challenge failed: %s", e)
                if result == "started":
                    self.stop_evt.wait(1.5)     # let gameStart count toward live_games
                    continue
                if result == "blocked":
                    # Lichess asked us to slow down: do not touch the next bot either.
                    wait = max(1.0, self.challenge_blocked_until - time.monotonic())
                    self.challenge_event.wait(wait)
                    self.challenge_event.clear()
                    continue
                # A declined bot is skipped for hours, so move straight to the next one. Only an
                # empty eligible pool waits the longer empty_retry.
                wait = self.cfg.bot_challenge_retry if result == "declined" else self.cfg.bot_challenge_empty
                self.challenge_event.wait(wait)
                self.challenge_event.clear()
            # All slots are busy: wait for a game to end (event) or the interval fallback.
            self.challenge_event.wait(self.cfg.bot_challenge_interval)
            self.challenge_event.clear()

    def _open_challenger_loop(self) -> None:
        """Keep one public challenge posted so humans (and bots) can take a game at any time.

        This is the invitation side of "humans can play Trident": unlike challenging a named
        person, an open challenge is opt-in for whoever accepts it, so it never spams anybody.
        """
        if self.stop_evt.wait(20.0):
            return
        while not self.stop_evt.is_set():
            try:
                self._refresh_open_challenge()
            except Exception as e:
                log.warning("open challenge failed: %s", e)
            self.challenge_event.wait(self.cfg.open_challenge_tick)
            self.challenge_event.clear()

    def _has_open_slot(self) -> bool:
        """A slot the standing public challenge may be offered into."""
        if not self.cfg.open_challenges:
            return False
        live = self.live_games() + self.pending_challenges
        if live >= self.cfg.max_games:
            return False
        with self.queue_lock:
            waiting = len(self.queue)
        if waiting and self.live_games() >= self.cfg.min_games and live + waiting >= self.cfg.max_games:
            return False
        return True

    def _refresh_open_challenge(self) -> None:
        if not self._has_open_slot():
            return
        fresh = time.time() - self.open_challenge_at < self.cfg.open_challenge_hold
        if self.open_challenge_id and fresh:
            return
        if not self.challenge_lock.acquire(blocking=False):
            return
        try:
            if not self._has_open_slot():
                return
            if self.open_challenge_id:                # retire the stale one first
                try:
                    self.api.cancel_challenge(self.open_challenge_id)
                except Exception:
                    pass                          # already taken or expired: nothing to cancel
                self.open_challenge_id = None
            form = self._open_challenge_form()
            ch = self.api.create_open_challenge(form)
            self.open_challenge_id = str(ch.get("id") or "")
            self.open_challenge_at = time.time()
            log.info("open challenge %s posted: %s+%s %s - anyone may accept",
                     self.open_challenge_id, form.get("clock.limit"), form.get("clock.increment"),
                     "rated" if form.get("rated") == "true" else "casual")
        finally:
            self.challenge_lock.release()

    def _retire_open_challenge(self) -> None:
        if not self.open_challenge_id:
            return
        stale, self.open_challenge_id = self.open_challenge_id, None
        self.open_challenge_at = 0.0
        try:
            self.api.cancel_challenge(stale)          # already accepted or expired: nothing to do
        except Exception:
            pass

    def _open_challenge_form(self) -> Dict[str, str]:
        limit, inc = self.rng.choice(self._open_challenge_times())
        form = {"clock.limit": str(limit), "clock.increment": str(inc),
                "rated": "true" if self.cfg.open_challenge_rated else "false",
                "variant": "standard"}
        name = self.cfg.open_challenge_name.strip()
        if name:
            form["name"] = name[:120]
        return form

    def _open_challenge_times(self) -> List[tuple]:
        out = []
        for part in self.cfg.open_challenge_times.split(","):
            try:
                limit, inc = part.strip().split("+")
                limit, inc = int(limit), int(inc)
            except ValueError:
                continue
            if 0 <= limit <= 10800 and 0 <= inc <= 60:
                out.append((limit, inc))
        return out or [(300, 0)]

    def _maybe_challenge_random_bot(self) -> str:
        if time.monotonic() < self.challenge_blocked_until:
            return "blocked"
        if not self._can_seek_bot():
            return ""
        if not self.challenge_lock.acquire(blocking=False):
            return ""
        try:
            if not self._can_seek_bot():
                return ""
            return self._challenge_random_bot()
        finally:
            self.challenge_lock.release()

    def _challenge_random_bot(self) -> str:
        form = self._random_bot_form()
        variant = form.get("variant", "standard")
        perf = variant if variant not in ("standard", "fromPosition") else self._perf_for_form(form)
        bot = self._pick_bot(self.api.online_bots(200), perf)
        if not bot:
            floor = self._challenge_floor(perf)
            if floor > 0:
                log.info("no online %s bot rated >= %.0f; not challenging",
                         perf or "any", floor)
            return "none"
        name = str(bot.get("username") or bot.get("id"))
        key = str(bot.get("id") or name).lower()
        log.info("challenging random bot %s%s (%s+%s, %s %s)", name,
                 " [preferred]" if self._is_preferred(bot) else "", form["clock.limit"],
                 form["clock.increment"], perf, self._bot_rating(bot, perf))
        self.pending_challenges += 1
        try:
            done = self._hold_challenge(name, form, self.cfg.bot_challenge_hold, "random bot")
            if time.monotonic() < self.challenge_blocked_until:
                return "blocked"                    # rate limited: not this bot's fault, no backoff
            if done == "accepted":
                self.active_opponents[key] = time.time() + 3600  # no duplicate while this opponent is playing
                self.bot_declines.pop(key, None)                 # it does accept us: forget the backoff
                log.info("random bot %s accepted; game starting", name)
                self._wait_for_game()
                return "started"
            refusals = self.bot_declines.get(key, 0) + 1
            self.bot_declines[key] = refusals
            skip = min(self.cfg.bot_decline_cooldown * 2 ** (refusals - 1), self.cfg.bot_decline_cooldown_max)
            self.bot_skip[key] = time.time() + skip
            log.info("random bot %s did not accept (%s); retry in %.0f min", name, done or "no answer", skip / 60)
            return "declined"
        finally:
            self.pending_challenges = max(0, self.pending_challenges - 1)

    @staticmethod
    def _perf_for_form(form: Dict[str, str]) -> str:
        """Lichess speed from the clock: estimated duration = initial + 40 * increment."""
        try:
            estimate = int(form.get("clock.limit", "0")) + 40 * int(form.get("clock.increment", "0"))
        except (TypeError, ValueError):
            return "blitz"
        if estimate < 180:
            return "bullet"
        if estimate < 480:
            return "blitz"
        if estimate < 1500:
            return "rapid"
        return "classical"

    @staticmethod
    def _bot_rating(bot: Dict[str, Any], perf: Optional[str]) -> float:
        perfs = bot.get("perfs") or {}
        entry = perfs.get(perf or "blitz") or {}
        try:
            return float(entry.get("rating") or 0)
        except (TypeError, ValueError):
            return 0.0

    def _is_preferred(self, bot: Dict[str, Any]) -> bool:
        if not self.prefer:
            return False
        profile = bot.get("profile") or {}
        haystack = " ".join(str(x or "") for x in (
            bot.get("id"), bot.get("username"), profile.get("bio"), profile.get("realName"),
            profile.get("links"))).lower()
        return any(needle in haystack for needle in self.prefer)

    def _challenge_floor(self, perf: Optional[str]) -> float:
        """Rating floor for picking an opponent; variant pools need a lower bar."""
        if perf in VARIANT_BOARDS or perf == "chess960":
            return self.cfg.bot_challenge_variant_min_rating
        return self.cfg.bot_challenge_min_rating

    def _pick_bot(self, bots: List[Dict[str, Any]], perf: Optional[str] = None) -> Optional[Dict[str, Any]]:
        now = time.time()
        self.bot_skip = {k: v for k, v in self.bot_skip.items() if v > now}
        self.active_opponents = {k: v for k, v in self.active_opponents.items() if v > now}
        me = (self.api.username or "").lower()
        base = [b for b in bots
                if str(b.get("title") or "").upper() == "BOT"
                and str(b.get("id") or "").lower() != me
                and str(b.get("id") or "").lower() not in self.bot_skip
                and str(b.get("id") or "").lower() not in self.active_opponents]
        preferred = [b for b in base if self._is_preferred(b)]
        floor = self._challenge_floor(perf)
        if floor > 0:
            qualified = [b for b in base if self._bot_rating(b, perf) >= floor]
        else:
            qualified = base
        # Preferred engine opponents (Stockfish, CCRL, Coda, StockDory, DarkOn, ...) first; they may
        # be slightly below the general floor but not below bot_preferred_min.
        preferred_ok = [b for b in preferred
                        if self._bot_rating(b, perf) >= self.cfg.bot_preferred_min]
        candidates = preferred_ok or qualified
        return self.rng.choice(candidates) if candidates else None

    def _random_bot_form(self) -> Dict[str, str]:
        limit, inc = self.rng.choice(self._bot_times())
        variant = "standard"
        variant_pool = sorted(self.variants - {"standard", "fromPosition"})
        if (self.cfg.bot_challenge_variants and variant_pool
                and self.live_variant_games() < max(1, self.cfg.variant_games_max)
                and self.rng.random() < 0.35):
            variant = self.rng.choice(variant_pool)
        return {"clock.limit": str(limit), "clock.increment": str(inc),
                "rated": "true" if self.cfg.bot_challenge_rated else "false",
                "variant": variant, "color": "random"}

    def _bot_times(self) -> List[tuple]:
        out = []
        for part in self.cfg.bot_challenge_times.split(","):
            try:
                limit, inc = part.strip().split("+")
                limit, inc = int(limit), int(inc)
            except ValueError:
                continue
            if 0 <= limit <= 10800 and 0 <= inc <= 60:
                out.append((limit, inc))
        return out or [(300, 0)]

    def _challenge_form(self, entry: Dict[str, Any]) -> Optional[Dict[str, str]]:
        """The original challenge, from the other side: the player keeps their colour."""
        tc = entry.get("timeControl") or {}
        color = str(entry.get("color") or "random").lower()
        form = {"rated": "true" if entry.get("rated") else "false",
                "color": {"white": "black", "black": "white"}.get(color, "random"),
                "variant": str(entry.get("variant") or "standard")}
        if tc.get("type") == "clock":
            form["clock.limit"] = str(int(tc.get("limit") or 0))
            form["clock.increment"] = str(int(tc.get("increment") or 0))
        elif tc.get("type") == "correspondence":
            form["days"] = str(int(tc.get("daysPerTurn") or 0))
        elif tc.get("type") != "unlimited":
            return None
        if form["variant"] == "fromPosition":
            if not entry.get("fen"):
                return None
            form["fen"] = str(entry["fen"])
        return form

    def describe(self) -> str:
        text = f"{', '.join(sorted(self.variants))}; clocks {self.cfg.min_initial}s to {self.cfg.max_initial // 60} min"
        if self.cfg.max_games > 1:
            text += f"; up to {self.cfg.max_games} games at once"
            if self.cfg.min_games > 0:
                text += f" (at least {self.cfg.min_games})"
        if self.cfg.accept_correspondence:
            text += "; correspondence and unlimited"
        if self.cfg.accept_humans:
            text += "; humans welcome"
        if self.cfg.open_challenges:
            text += "; public challenge posted"
        return text

    # -- lifecycle ----------------------------------------------------------------------------
    def request_stop(self) -> None:
        """Safe from a signal handler: the main loop notices and shuts down."""
        self.stop_evt.set()
        self.api.close_streams()

    def run(self) -> int:
        if not self.cfg.lichess_token:
            log.error("no LICHESS_TOKEN: put it in %s", ROOT / ".env")
            return EXIT_CONFIG
        if not self.engine_path.is_file():
            log.error("engine not found: %s (set TRIDENT_ENGINE)", self.engine_path)
            return EXIT_CONFIG
        try:
            account = self.api.account()
        except LichessAuthError:
            log.error("Lichess rejected the token")
            return EXIT_CONFIG
        except Exception as e:
            log.error("cannot reach Lichess: %s", e)
            return 1
        if str(account.get("title") or "").upper() != "BOT":
            log.error("%s is not a BOT account; refusing to play (an engine on a normal account is cheating)",
                      account.get("username"))
            return EXIT_CONFIG
        chat = (f"{BANK_SIZE} recorded lines (instant)"
                + (f" + live AI {self.cfg.nvidia_model}" if self.cfg.ai_chat and self.llm else ""))
        log.info("Trident online as %s | %s | engine %s | chat: %s", self.api.username, self.describe(),
                 self.engine_path, chat)
        log.info("game log: %s", GAMES_DIR)
        threading.Thread(target=self._sync_games, daemon=True, name="game-sync").start()
        threading.Thread(target=self._checkin_loop, daemon=True, name="checkin").start()
        threading.Thread(target=self._queue_worker, daemon=True, name="queue").start()
        if self.cfg.bot_challenges:
            threading.Thread(target=self._bot_challenger_loop, daemon=True, name="bot-challenges").start()
        if self.cfg.open_challenges:
            threading.Thread(target=self._open_challenger_loop, daemon=True, name="open-challenge").start()
        try:
            while not self.stop_evt.is_set():
                try:
                    for ev in self.api.stream_events(self.stop_evt):
                        try:
                            self._event(ev)
                        except Exception as e:
                            log.warning("event failed: %s", e)
                except LichessAuthError:
                    log.error("Lichess rejected the token")
                    return EXIT_CONFIG
                except Exception as e:
                    log.warning("event stream: %s", e)
                self.stop_evt.wait(5.0)
        finally:
            self._shutdown()
        return 0

    def _shutdown(self) -> None:
        with self.lock:
            sessions = list(self.sessions.values())
        for session in sessions:
            if session.is_alive():
                # live games are resigned (with a goodbye line); correspondence games just continue later
                session.stop(resign=self.cfg.resign_on_stop and not session.slow)
        for session in sessions:
            session.join(timeout=10.0)
        if self.open_challenge_id:
            try:
                self.api.cancel_challenge(self.open_challenge_id)
            except Exception:
                pass
            self.open_challenge_id = None
        self.talker.close()
        log.info("Trident offline")

    # -- correspondence -----------------------------------------------------------------------
    def _checkin_loop(self) -> None:
        if self.stop_evt.wait(2.0):                   # let the event stream resume games first
            return
        while True:
            self.check_in()
            if self.stop_evt.wait(self.cfg.correspondence_checkin):
                return

    def check_in(self) -> None:
        """Reconnect to ongoing games.

        Live games are joined even when it is the opponent's move, so a restart (deploy, crash,
        migration) never leaves a fast game unattended until the next check-in: the session simply
        waits for the opponent and answers immediately when the turn arrives. Correspondence games
        are only joined on our turn, so no engine is held for days between moves.
        """
        try:
            games = self.api.playing()
        except Exception as e:
            log.info("check-in failed: %s", e)
            return
        with self.lock:
            self.correspondence = {str(g.get("gameId")) for g in games if g.get("speed") == "correspondence"}
        for game in games:
            game_id = game.get("gameId")
            if not game_id:
                continue
            if game.get("speed") == "correspondence" and not game.get("isMyTurn"):
                continue
            self._start_game(str(game_id), game)

    # -- events -------------------------------------------------------------------------------
    def _event(self, ev: Dict[str, Any]) -> None:
        kind = ev.get("type")
        if kind == "challenge":
            self._challenge(ev.get("challenge") or {})
        elif kind == "gameStart":
            game = ev.get("game") or {}
            game_id = str(game.get("gameId") or game.get("id") or "")
            if game_id:
                if game.get("speed") == "correspondence":
                    with self.lock:
                        self.correspondence.add(game_id)
                self._start_game(game_id, game)
        elif kind == "gameFinish":
            game = ev.get("game") or {}
            game_id = str(game.get("gameId") or game.get("id") or "")
            with self.lock:
                self.correspondence.discard(game_id)
            log.info("game %s finished", game_id)
            if game_id:
                threading.Thread(target=self._log_game, args=(game_id,), daemon=True,
                                 name=f"log-{game_id}").start()

    def _challenge(self, ch: Dict[str, Any]) -> None:
        challenge_id = str(ch.get("id") or "")
        challenger = ch.get("challenger") or {}
        who = str(challenger.get("name") or challenger.get("id") or "someone")
        me = (self.api.username or "").lower()
        if (not challenge_id or ch.get("direction") == "out"
                or str(challenger.get("id") or challenger.get("name") or "").lower() == me):
            return                                # our own outgoing challenge, echoed back
        reason = self.challenge_reason(ch)
        if reason:
            queued = (reason == "later" and (ch.get("timeControl") or {}).get("type") == "clock"
                      and self.queue_challenge(ch))
            log.info("declined %s's challenge (%s%s)", who, reason, ", queued" if queued else "")
            try:
                self.api.decline(challenge_id, reason)
            except Exception as e:
                log.warning("decline failed: %s", e)
            return
        tc = ch.get("timeControl") or {}
        log.info("accepting %s's challenge: %s %s", who, (ch.get("variant") or {}).get("key", "standard"),
                 tc.get("show") or tc.get("type"))
        try:
            self.api.accept(challenge_id)
        except Exception as e:
            log.warning("accept failed: %s", e)

    def is_owner(self, ch: Dict[str, Any]) -> bool:
        owner = self.cfg.owner.strip().lower()
        who = ch.get("challenger") or {}
        return bool(owner) and owner in (str(who.get("id") or "").lower(), str(who.get("name") or "").lower())

    def challenge_reason(self, ch: Dict[str, Any]) -> Optional[str]:
        """None to accept, or Lichess's decline reason. "later" on a live game is queued, not lost."""
        if ch.get("status") not in (None, "created"):
            return "generic"
        variant = str((ch.get("variant") or {}).get("key") or "standard")
        if variant not in self.variants:
            # "standard": not accepting variants at all; "variant": not this variant
            return "standard" if self.variants == {"standard"} else "variant"
        if (variant in VARIANT_BOARDS and self.cfg.variant_games_max > 0
                and self.live_variant_games() >= self.cfg.variant_games_max):
            return "later"                        # the python search is single interpreter: cap it
        if variant == "fromPosition" and not playable_fen(ch.get("initialFen")):
            return "generic"
        tc = ch.get("timeControl") or {}
        if tc.get("type") == "clock":
            limit = int(tc.get("limit") or 0)
            if limit < self.cfg.min_initial:
                return "tooFast"
            if limit > self.cfg.max_initial:
                return "tooSlow"
            free = self.cfg.max_games - self.live_games() - self.pending_challenges
            with self.queue_lock:
                waiting = len(self.queue)
            # Queue somebody who has no free slot, or who would jump ahead of people already
            # waiting. With several slots open at once, humans are accepted straight away.
            if free <= 0 or waiting >= free or self.challenge_lock.locked():
                return "later"
        elif tc.get("type") in ("correspondence", "unlimited"):
            if not self.cfg.accept_correspondence:
                return "timeControl"
            with self.lock:
                if len(self.correspondence) >= self.cfg.max_correspondence:
                    return "later"
        else:
            return "timeControl"
        if ch.get("rated") and not self.cfg.accept_rated:
            return "casual"                       # "please send me a casual challenge instead"
        if not ch.get("rated") and not self.cfg.accept_casual:
            return "rated"
        is_bot = self._challenger_is_bot(ch)
        if is_bot and not self.cfg.accept_bots:
            return "noBot"
        if not self.cfg.accept_humans and not is_bot:
            return "generic"                          # training mode: humans are declined outright
        if is_bot and self._bot_cap_reached():
            return "later"                            # keep the engines deep; humans still get slots
        return None

    def _start_game(self, game_id: str, info: Dict[str, Any]) -> None:
        # A game just started (ours or theirs): retire the public challenge so a second person
        # cannot accept it while Trident is busy. If it was the one accepted, the cancel is a
        # no-op. The open-challenge loop posts a fresh one when the game ends.
        self._retire_open_challenge()
        with self.lock:
            current = self.sessions.get(game_id)
            if current is not None and current.is_alive():
                return                            # already connected to this game
            if self.live_games() >= self.cfg.max_games:
                log.warning("game %s started while %d live game(s) are on: aborting it", game_id, self.live_games())
                try:
                    self.api.abort(game_id)
                except Exception:
                    pass
                return
            session = GameSession(self, game_id, info)
            self.sessions[game_id] = session
        self.queue_event.set()
        log.info("game %s: connecting", game_id)
        session.start()

    def game_done(self, session: GameSession) -> None:
        with self.lock:
            if self.sessions.get(session.game_id) is session:
                del self.sessions[session.game_id]
            if session.ended:
                self.correspondence.discard(session.game_id)
        self.queue_event.set()                    # play the next one waiting
        self.challenge_event.set()                # challenge the next bot immediately

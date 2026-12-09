"""Trident's settings: a .env file in the project folder, overridden by real environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def _bool(value: str) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def contempt_for_rating(opp_rating: int, base: int) -> int:
    """Rating-gated contempt: press for a win against weaker bots, never against stronger ones.

    A repetition draw is wasted against bots Trident can out-play, so it dislikes draws (positive
    contempt) there. At/above 2900 it is the underdog and a draw is a good result, so contempt is 0.
    Unknown strength (rating 0, e.g. a friend challenge) is treated as "no rating at stake" and gets
    the full base value, which only affects style, never Elo.
    """
    if base <= 0:
        return 0
    if opp_rating <= 0:
        return base
    if opp_rating >= 2900:
        return 0
    if opp_rating >= 2750:
        return base // 3
    if opp_rating >= 2600:
        return (2 * base) // 3
    return base


def parse_engine_options(text: str) -> Dict[str, Any]:
    """Turn "Key=Value,Key=Value" into a UCI option dict.

    ``true``/``false`` (any case) become bools, bare integers become ints, everything else stays a
    string. Empty pieces and pieces without ``=`` are ignored, so a typo cannot crash a game.
    """
    out: Dict[str, Any] = {}
    for piece in str(text or "").split(","):
        piece = piece.strip()
        if not piece or "=" not in piece:
            continue
        key, value = piece.split("=", 1)
        key, value = key.strip(), value.strip()
        if not key:
            continue
        low = value.lower()
        if low in ("true", "false"):
            out[key] = low == "true"
        elif value.lstrip("-").isdigit():
            out[key] = int(value)
        else:
            out[key] = value
    return out


# environment variable -> (Config field, converter)
ENV: Dict[str, Tuple[str, Callable[[str], Any]]] = {
    "LICHESS_TOKEN": ("lichess_token", str),
    "LICHESS_API": ("api_base", str),
    "NVIDIA_API_KEY": ("nvidia_api_key", str),
    "NVIDIA_MODEL": ("nvidia_model", str),
    "TRIDENT_ENGINE": ("engine", str),
    "TRIDENT_HASH_MB": ("hash_mb", int),
    "TRIDENT_THREADS": ("threads", int),
    "TRIDENT_GAMBITS": ("gambits", _bool),
    "TRIDENT_ENGINE_OPTIONS": ("engine_options", str),
    "TRIDENT_CONTEMPT": ("contempt", int),
    "TRIDENT_VARIANTS": ("variants", str),
    "TRIDENT_VARIANT_GAMES_MAX": ("variant_games_max", int),
    "TRIDENT_MIN_INITIAL": ("min_initial", int),
    "TRIDENT_MAX_INITIAL": ("max_initial", int),
    "TRIDENT_ACCEPT_CORRESPONDENCE": ("accept_correspondence", _bool),
    "TRIDENT_MAX_GAMES": ("max_games", int),
    "TRIDENT_MIN_GAMES": ("min_games", int),
    "TRIDENT_BOT_GAMES_MAX": ("bot_games_max", int),
    "TRIDENT_OWNER": ("owner", str),
    "TRIDENT_QUEUE_MAX": ("queue_max", int),
    "TRIDENT_QUEUE_HOLD": ("queue_hold", float),
    "TRIDENT_BOT_CHALLENGES": ("bot_challenges", _bool),
    "TRIDENT_BOT_CHALLENGE_VARIANTS": ("bot_challenge_variants", _bool),
    "TRIDENT_BOT_CHALLENGE_INTERVAL": ("bot_challenge_interval", float),
    "TRIDENT_BOT_CHALLENGE_INITIAL": ("bot_challenge_initial", float),
    "TRIDENT_BOT_CHALLENGE_HOLD": ("bot_challenge_hold", float),
    "TRIDENT_BOT_CHALLENGE_TIMES": ("bot_challenge_times", str),
    "TRIDENT_BOT_CHALLENGE_RATED": ("bot_challenge_rated", _bool),
    "TRIDENT_BOT_CHALLENGE_MIN_RATING": ("bot_challenge_min_rating", float),
    "TRIDENT_BOT_CHALLENGE_VARIANT_MIN_RATING": ("bot_challenge_variant_min_rating", float),
    "TRIDENT_BOT_CHALLENGE_RETRY": ("bot_challenge_retry", float),
    "TRIDENT_BOT_CHALLENGE_EMPTY": ("bot_challenge_empty", float),
    "TRIDENT_BOT_DECLINE_COOLDOWN": ("bot_decline_cooldown", float),
    "TRIDENT_BOT_DECLINE_COOLDOWN_MAX": ("bot_decline_cooldown_max", float),
    "TRIDENT_BOT_PREFER": ("bot_prefer", str),
    "TRIDENT_BOT_PREFERRED_MIN": ("bot_preferred_min", float),
    "TRIDENT_OPEN_CHALLENGES": ("open_challenges", _bool),
    "TRIDENT_OPEN_CHALLENGE_TICK": ("open_challenge_tick", float),
    "TRIDENT_OPEN_CHALLENGE_HOLD": ("open_challenge_hold", float),
    "TRIDENT_OPEN_CHALLENGE_TIMES": ("open_challenge_times", str),
    "TRIDENT_OPEN_CHALLENGE_RATED": ("open_challenge_rated", _bool),
    "TRIDENT_OPEN_CHALLENGE_NAME": ("open_challenge_name", str),
    "TRIDENT_ACCEPT_HUMANS": ("accept_humans", _bool),
    "TRIDENT_MAX_CORRESPONDENCE": ("max_correspondence", int),
    "TRIDENT_CORRESPONDENCE_MOVE_TIME": ("correspondence_move_time", float),
    "TRIDENT_CORRESPONDENCE_CHECKIN": ("correspondence_checkin", float),
    "TRIDENT_ACCEPT_RATED": ("accept_rated", _bool),
    "TRIDENT_ACCEPT_CASUAL": ("accept_casual", _bool),
    "TRIDENT_ACCEPT_BOTS": ("accept_bots", _bool),
    "TRIDENT_TALK": ("talk", _bool),
    "TRIDENT_TALK_GAP": ("min_talk_gap", float),
    "TRIDENT_REPLY": ("reply_to_chat", _bool),
    "TRIDENT_AI_CHAT": ("ai_chat", _bool),
    "TRIDENT_MAX_REPLIES": ("max_replies_per_game", int),
    "TRIDENT_LLM_RPM": ("llm_rpm", int),
    "TRIDENT_LLM_PER_DAY": ("llm_per_day", int),
    "TRIDENT_MAX_MOVE_TIME": ("max_move_time", float),
    "TRIDENT_RESIGN_ON_STOP": ("resign_on_stop", _bool),
}


def read_env_file(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        text = path.read_text()
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


@dataclass
class Config:
    lichess_token: str = ""
    api_base: str = "https://lichess.org"
    nvidia_api_key: str = ""
    nvidia_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    engine: str = ""                   # empty: ./engine/trident, then ~/Trident/trident
    hash_mb: int = 256
    threads: int = 1
    gambits: bool = False              # False = full strength; True = Trident's aggressive gambit style
    # Extra UCI options for the engine, e.g. "LowMaterialGuard=true,GambitVariety=40". Parsed as
    # key=value pairs and applied last, so they override the built-in settings. Values that look
    # like integers become ints; true/false become bools; anything else stays a string.
    engine_options: str = ""
    # Rating-gated draw contempt, in centipawns: how much Trident dislikes a repetition/50-move draw
    # and plays on for a win. 0 = off. Applied only against opponents below 2900 (see
    # contempt_for_rating); against stronger bots a draw is a good result and contempt stays 0.
    contempt: int = 0
    # Everything with standard chess rules plus the Lichess variants. Chess960 and the
    # standard-rules variants run on the Trident engine; drops, explosions, forced
    # captures and the other win conditions run on the small python-chess search.
    variants: str = ("standard,fromPosition,chess960,kingOfTheHill,threeCheck,antichess,"
                     "atomic,horde,racingKings,crazyhouse")
    variant_games_max: int = 2          # simultaneous python-search variant games (0 = no cap)
    min_initial: int = 0               # seconds of initial clock: 0 = UltraBullet and 0+1 too
    max_initial: int = 10800           # 180 minutes, Lichess's longest
    accept_correspondence: bool = True # correspondence (days per move) and unlimited games
    max_games: int = 1                 # live games at once (each uses its own engine process)
    min_games: int = 0                 # keep at least this many live games going (0 = max only)
    bot_games_max: int = 0             # cap on live bot-vs-bot games (0 = no separate cap); humans
                                       # may still fill up to max_games. On a small CPU this keeps
                                       # the engines deep instead of starving five searches at once.
    owner: str = ""                    # this user goes to the front of the queue
    queue_max: int = 20                # challenges kept while a live game is on
    queue_hold: float = 120.0          # seconds to keep a queued challenge open when Trident challenges back
    bot_challenges: bool = True        # when idle, challenge a random online bot now and then
    bot_challenge_variants: bool = True # sometimes challenge a random bot at a variant instead
    bot_challenge_interval: float = 1800.0
    bot_challenge_initial: float = 120.0
    bot_challenge_hold: float = 30.0
    bot_challenge_times: str = "300+0,600+0,180+2,300+3"
    bot_challenge_rated: bool = False
    bot_challenge_min_rating: float = 0.0   # only challenge bots at least this strong in the chosen TC
    bot_challenge_variant_min_rating: float = 1500.0  # variant pools are shallower than standard
    bot_challenge_retry: float = 2.0        # after a declined challenge, try the next bot after this many seconds
    bot_challenge_empty: float = 60.0       # no eligible bot online: wait this long before looking again
    # A bot that declines or times out is skipped; the wait doubles per refusal (20 min, 40, 80, ...) and
    # is capped here. A blanket 6 h skip empties the small >=3000 pool for the rest of the day.
    bot_decline_cooldown: float = 1200.0
    bot_decline_cooldown_max: float = 21600.0
    bot_prefer: str = ""                     # comma-separated name/bio keywords to prefer (Stockfish, CCRL, ...)
    bot_preferred_min: float = 2800.0        # preferred bots may sit below the general rating floor
    accept_humans: bool = True               # False = training mode: decline every human challenge
    # A public ("open") challenge is a standing invitation anyone can take, unlike the random-bot
    # one. It is the polite way for a bot to invite humans: no unsolicited challenge to a person.
    open_challenges: bool = True
    open_challenge_tick: float = 60.0         # how often to check whether the open challenge needs refreshing
    open_challenge_hold: float = 1800.0       # replace the open challenge after this many seconds
    open_challenge_times: str = "180+2,300+0,600+0"
    open_challenge_rated: bool = False
    open_challenge_name: str = "Trident - spear the fish"
    max_correspondence: int = 10       # correspondence/unlimited games at once, on top of live ones
    correspondence_move_time: float = 10.0
    correspondence_checkin: float = 300.0    # seconds between looks for correspondence games to move in
    correspondence_linger: float = 150.0     # stay connected this long after moving, then disconnect
    accept_rated: bool = True
    accept_casual: bool = True
    accept_bots: bool = True
    talk: bool = True                  # a line after each move
    min_talk_gap: float = 2.0          # seconds between ordinary lines (bullet skips some)
    reply_to_chat: bool = True
    ai_chat: bool = False               # ask the AI live for chat? off = instant recorded lines
    max_replies_per_game: int = 30
    llm_rpm: int = 10                  # NVIDIA's free tier allows 40 requests/min per account, all uses together
    llm_per_day: int = 2000
    max_move_time: float = 15.0        # ceiling only: the clock formula decides what is safe
    min_move_time: float = 0.08
    # False: stopping/restarting doesn't resign - after a restart it reconnects and plays on (if it stays
    # off, the opponent can claim the win). True: live games are resigned, with a goodbye line.
    resign_on_stop: bool = False

    @classmethod
    def load(cls, env_file: Optional[Path] = None, environ: Optional[Dict[str, str]] = None) -> "Config":
        values = read_env_file(ENV_FILE if env_file is None else env_file)
        env = os.environ if environ is None else environ
        values.update({k: v for k, v in env.items() if k in ENV and v != ""})
        cfg = cls()
        for key, raw in values.items():
            if key not in ENV:
                continue
            attr, convert = ENV[key]
            try:
                setattr(cfg, attr, convert(raw))
            except (TypeError, ValueError):
                raise SystemExit(f"bad value for {key}: {raw!r}")
        return cfg

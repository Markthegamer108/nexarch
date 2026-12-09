#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mark Ivanovskyy
"""Trident Arena - the online server for the Trident chess client.

One process, one SQLite file, stdlib + python-chess. Designed for a 1 GB
VPS (roughly 20 MB resident), not for chess.com scale.

What it does
------------
* anonymous rooms (the original "Play online" flow, kept compatible)
* accounts: username + password (PBKDF2), bearer sessions
* quick match by time control (60+0 / 180+0 / 40/15), rating-aware
* server-authoritative clocks: the client can never fake time
* Elo per time control, leaderboards
* chat with a profanity filter and a rate limit
* draw offers, resign, abort, reports
* spectating of live games
* engine catalog served from a JSON file so the desktop client can install
  engines without a restart
* anonymous-game / telemetry sink (/collect)

Everything that matters is server-side: legal moves, turn order, clocks,
results and ratings. The client is a renderer plus input.

Run:
    python3 arena_server.py --host 127.0.0.1 --port 8090 \
        --db /home/ubuntu/trident/arena.db \
        --catalog /home/ubuntu/trident/engines.json \
        --games /home/ubuntu/trident/anon-games.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import chess

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

SERVER_NAME = "TridentArena/1.0"
SESSION_TTL = 30 * 24 * 3600
QUEUE_TTL = 5 * 60
GAME_IDLE_TTL = 24 * 3600
MAX_NAME = 24
MAX_CHAT = 300

# Time controls the arena accepts. base in seconds, moves=0 -> no reset,
# inc in seconds.
TCS = {
    "bullet": {"base": 60, "inc": 0, "moves": 0},
    "blitz": {"base": 180, "inc": 0, "moves": 0},
    "classical": {"base": 900, "inc": 0, "moves": 40},
}

# A deliberately small filter. Normalised (leetspeak folded, repeats
# collapsed, separators dropped) before matching, so "sh1t" and "s h i t"
# both hit. Kept short: it is a speed bump, not a linguistics project.
_BAD_WORDS = (
    "fuck", "fuk", "fck", "shit", "sh1t", "bitch", "bastard", "asshole",
    "arsehole", "cunt", "dick", "cock", "pussy", "whore", "slut", "rape",
    "nigger", "nigga", "faggot", "fag", "retard", "kike", "spic", "chink",
    "tranny", "dyke", "wanker", "twat", "bollocks", "prick", "motherfucker",
    "stfu", "kys",
)

_LEET = str.maketrans({
    "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
    "@": "a", "$": "s", "!": "i", "|": "i",
})


def normalise(text: str) -> str:
    text = (text or "").lower().translate(_LEET)
    text = re.sub(r"[^a-z]", "", text)
    return re.sub(r"(.)\1{2,}", r"\1", text)


def has_profanity(text: str) -> bool:
    flat = normalise(text)
    if not flat:
        return False
    return any(word.replace(" ", "") in flat for word in _BAD_WORDS)


def clean_name(name: str) -> str:
    name = (name or "").strip()[:MAX_NAME]
    name = re.sub(r"[^A-Za-z0-9 _-]", "", name)
    if len(name) < 2 or has_profanity(name):
        return "Guest"
    return name


def clean_chat(text: str) -> str:
    text = (text or "").strip()[:MAX_CHAT]
    if has_profanity(text):
        return re.sub(r"\S+", "*", text)
    return text


def parse_tc(name: str) -> dict | None:
    name = (name or "").strip().lower()
    if not name:
        return None
    if name in TCS:
        return TCS[name]
    for key, tc in TCS.items():
        if tc_label(tc) == name:
            return tc
    # Accept explicit controls the client may send: "60+0", "180+2", "40/15".
    try:
        if "/" in name:
            moves, minutes = name.split("/", 1)
            return {"base": int(float(minutes) * 60), "inc": 0, "moves": int(moves)}
        if "+" in name:
            base, inc = name.split("+", 1)
            return {"base": int(float(base)), "inc": int(float(inc)), "moves": 0}
    except (ValueError, TypeError):
        return None
    return None


def tc_label(tc: dict) -> str:
    if tc["moves"]:
        return f"{tc['moves']}/{tc['base'] // 60}"
    return f"{tc['base']}+{tc['inc']}"


def tc_key(label: str) -> str:
    """Map a stored display label ("180+0", "40/15") back to its rating key."""
    if label in TCS:
        return label
    for key, tc in TCS.items():
        if tc_label(tc) == label:
            return key
    return ""


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    username  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    salt      BLOB NOT NULL,
    pw_hash   BLOB NOT NULL,
    created   REAL NOT NULL,
    banned    INTEGER NOT NULL DEFAULT 0,
    avatar    BLOB,
    avatar_mime TEXT NOT NULL DEFAULT '',
    avatar_updated REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
    token     TEXT PRIMARY KEY,
    user_id   INTEGER NOT NULL,
    created   REAL NOT NULL,
    last_seen REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ratings (
    user_id   INTEGER NOT NULL,
    tc        TEXT NOT NULL,
    rating    REAL NOT NULL DEFAULT 1500,
    games     INTEGER NOT NULL DEFAULT 0,
    wins      INTEGER NOT NULL DEFAULT 0,
    losses    INTEGER NOT NULL DEFAULT 0,
    draws     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, tc)
);
CREATE TABLE IF NOT EXISTS games (
    id          TEXT PRIMARY KEY,
    white_user  INTEGER,
    black_user  INTEGER,
    white_name  TEXT NOT NULL,
    black_name  TEXT NOT NULL,
    white_token TEXT NOT NULL,
    black_token TEXT NOT NULL,
    tc          TEXT NOT NULL DEFAULT '',
    rated       INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'waiting',
    result      TEXT NOT NULL DEFAULT '',
    reason      TEXT NOT NULL DEFAULT '',
    fen         TEXT NOT NULL,
    moves       TEXT NOT NULL DEFAULT '[]',
    clock_base  REAL NOT NULL DEFAULT 0,
    clock_inc   REAL NOT NULL DEFAULT 0,
    clock_moves INTEGER NOT NULL DEFAULT 0,
    clock_w     REAL NOT NULL DEFAULT 0,
    clock_b     REAL NOT NULL DEFAULT 0,
    moves_to_go INTEGER NOT NULL DEFAULT 0,
    deadline    REAL NOT NULL DEFAULT 0,
    turn_started REAL NOT NULL DEFAULT 0,
    offer       TEXT NOT NULL DEFAULT '',
    flags       TEXT NOT NULL DEFAULT '{}',
    mode        TEXT NOT NULL DEFAULT '1v1',
    seats       TEXT NOT NULL DEFAULT '[]',
    created     REAL NOT NULL,
    last        REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS queue (
    user_id INTEGER PRIMARY KEY,
    tc      TEXT NOT NULL,
    joined  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
    user_id INTEGER PRIMARY KEY,
    game_id TEXT NOT NULL,
    token   TEXT NOT NULL,
    color   TEXT NOT NULL,
    ack     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS chat (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL,
    user_id INTEGER,
    name    TEXT NOT NULL,
    text    TEXT NOT NULL,
    ts      REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    reporter_id INTEGER,
    target_id   INTEGER,
    game_id     TEXT,
    reason      TEXT NOT NULL,
    created     REAL NOT NULL,
    status      TEXT NOT NULL DEFAULT 'open'
);
CREATE INDEX IF NOT EXISTS idx_chat_game ON chat(game_id, id);
CREATE INDEX IF NOT EXISTS idx_games_status ON games(status);
CREATE INDEX IF NOT EXISTS idx_ratings_tc ON ratings(tc, rating DESC);
"""


class Store:
    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self._migrate()
        self.db.commit()

    def _migrate(self):
        """Add columns introduced after the first deploy, without losing data."""
        def columns(table):
            return {r["name"] for r in
                    self.db.execute(f"PRAGMA table_info({table})").fetchall()}

        user_cols = columns("users")
        for name, decl in (
            ("avatar", "BLOB"),
            ("avatar_mime", "TEXT NOT NULL DEFAULT ''"),
            ("avatar_updated", "REAL NOT NULL DEFAULT 0"),
        ):
            if name not in user_cols:
                self.db.execute(f"ALTER TABLE users ADD COLUMN {name} {decl}")

        game_cols = columns("games")
        for name, decl in (
            ("mode", "TEXT NOT NULL DEFAULT '1v1'"),
            ("seats", "TEXT NOT NULL DEFAULT '[]'"),
        ):
            if name not in game_cols:
                self.db.execute(f"ALTER TABLE games ADD COLUMN {name} {decl}")

    # -- helpers ---------------------------------------------------------
    def one(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchone()

    def all(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def run(self, sql, args=()):
        with self.lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur

    # -- users -----------------------------------------------------------
    def create_user(self, username: str, password: str):
        salt = secrets.token_bytes(16)
        pw = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
        try:
            cur = self.run(
                "INSERT INTO users(username, salt, pw_hash, created) VALUES(?,?,?,?)",
                (username, salt, pw, time.time()),
            )
        except sqlite3.IntegrityError:
            return None
        return self.user(cur.lastrowid)

    def user(self, user_id: int):
        return self.one("SELECT * FROM users WHERE id=?", (user_id,))

    def user_by_name(self, username: str):
        return self.one("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,))

    def check_password(self, user, password: str) -> bool:
        if user is None:
            return False
        pw = hashlib.pbkdf2_hmac("sha256", password.encode(), user["salt"], 200_000)
        return hmac.compare_digest(pw, user["pw_hash"])

    # -- sessions --------------------------------------------------------
    def new_session(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        self.run(
            "INSERT INTO sessions(token, user_id, created, last_seen) VALUES(?,?,?,?)",
            (token, user_id, time.time(), time.time()),
        )
        return token

    def session_user(self, token: str):
        if not token:
            return None
        row = self.one("SELECT * FROM sessions WHERE token=?", (token,))
        if row is None:
            return None
        if time.time() - row["created"] > SESSION_TTL:
            self.run("DELETE FROM sessions WHERE token=?", (token,))
            return None
        self.run("UPDATE sessions SET last_seen=? WHERE token=?", (time.time(), token))
        return self.user(row["user_id"])

    # -- ratings ---------------------------------------------------------
    def rating_row(self, user_id: int, tc: str):
        row = self.one("SELECT * FROM ratings WHERE user_id=? AND tc=?", (user_id, tc))
        if row is None:
            self.run("INSERT INTO ratings(user_id, tc) VALUES(?,?)", (user_id, tc))
            row = self.one("SELECT * FROM ratings WHERE user_id=? AND tc=?", (user_id, tc))
        return row

    def apply_result(self, tc: str, white_id: int, black_id: int, score_white: float):
        white = self.rating_row(white_id, tc)
        black = self.rating_row(black_id, tc)
        ra, rb = white["rating"], black["rating"]
        ea = 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))
        ka = 40.0 if white["games"] < 10 else 32.0
        kb = 40.0 if black["games"] < 10 else 32.0
        na = ra + ka * (score_white - ea)
        nb = rb + kb * ((1.0 - score_white) - (1.0 - ea))
        for uid, new, score in ((white_id, na, score_white), (black_id, nb, 1.0 - score_white)):
            win = 1 if score > 0.99 else 0
            loss = 1 if score < 0.01 else 0
            draw = 1 if win == 0 and loss == 0 else 0
            self.run(
                "UPDATE ratings SET rating=?, games=games+1, wins=wins+?, losses=losses+?, draws=draws+? "
                "WHERE user_id=? AND tc=?",
                (new, win, loss, draw, uid, tc),
            )
        return (round(na), round(nb))


STORE: Store


# ---------------------------------------------------------------------------
# games
# ---------------------------------------------------------------------------

def new_game_id() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(6))


def game_row(game_id: str):
    return STORE.one("SELECT * FROM games WHERE id=?", (game_id.upper(),))


TEAM_TC = "team4"


def avatar_colour(name: str) -> str:
    digest = hashlib.sha256((name or "?").encode()).digest()
    hue = digest[0] * 360 // 256
    return f"hsl({hue}, 55%, 42%)"


def avatar_svg(name: str) -> bytes:
    initials = "".join(part[0] for part in (name or "?").split()[:2]).upper() or "?"
    initials = (initials or (name or "?")[0]).upper()[:2]
    colour = avatar_colour(name)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
        f'<rect width="128" height="128" rx="64" fill="{colour}"/>'
        '<text x="64" y="64" dy=".35em" text-anchor="middle" '
        'font-family="Helvetica,Arial,sans-serif" font-size="52" font-weight="600" '
        f'fill="#ffffff">{initials}</text></svg>'
    )
    return svg.encode()


def team_rating(user_ids):
    if not user_ids:
        return 1500.0
    return sum(STORE.rating_row(uid, TEAM_TC)["rating"] for uid in user_ids) / len(user_ids)


def apply_team_result(white_ids, black_ids, score_white: float):
    ra, rb = team_rating(white_ids), team_rating(black_ids)
    ea = 1.0 / (1.0 + 10 ** ((rb - ra) / 400.0))
    for ids, score, expected in (
        (white_ids, score_white, ea),
        (black_ids, 1.0 - score_white, 1.0 - ea),
    ):
        delta = 32.0 * (score - expected)
        win = 1 if score == 1.0 else 0
        loss = 1 if score == 0.0 else 0
        draw = 1 if score == 0.5 else 0
        for uid in ids:
            row = STORE.rating_row(uid, TEAM_TC)
            STORE.run(
                "UPDATE ratings SET rating=?, games=games+1, wins=wins+?, losses=losses+?, draws=draws+? "
                "WHERE user_id=? AND tc=?",
                (row["rating"] + delta, win, loss, draw, uid, TEAM_TC),
            )


def seat_entries(row):
    try:
        return json.loads(row["seats"] or "[]")
    except (ValueError, TypeError):
        return []


def seat_color(row, token: str):
    """Token -> 'w'/'b' for a 2v2 seat, '' otherwise."""
    if not token:
        return ""
    for seat in seat_entries(row):
        if seat.get("token") and hmac.compare_digest(str(seat["token"]), token):
            return seat.get("team") or ""
    return ""


def avatar_id(row, uid):
    if not uid:
        return None
    user = STORE.user(uid)
    if user is None:
        return None
    return {"id": uid, "updated": user["avatar_updated"] or 0}


def game_state(row, since: int = 0, viewer: str = ""):
    board = chess.Board(row["fen"])
    moves = json.loads(row["moves"])
    ucis = [m["u"] if isinstance(m, dict) else m for m in moves]
    outcome = board.outcome(claim_draw=True)
    status, result, reason = row["status"], row["result"], row["reason"]
    if outcome and status == "playing":
        status, result = "finished", outcome.result()
        reason = outcome.termination.name.lower()

    now = time.time()
    clock_w, clock_b = row["clock_w"], row["clock_b"]
    if status == "playing" and row["clock_base"] > 0 and row["deadline"] > 0:
        left = row["deadline"] - now
        if board.turn == chess.WHITE:
            clock_w = max(0.0, left)
        else:
            clock_b = max(0.0, left)

    players = {}
    mode = row["mode"] or "1v1"
    seats = seat_entries(row)
    if mode == "2v2" and seats:
        for team in ("w", "b"):
            members = [s for s in seats if s.get("team") == team]
            ids = [s["user"] for s in members if s.get("user")]
            names = [s.get("name") or "Seat" for s in members]
            players["white" if team == "w" else "black"] = {
                "name": " / ".join(names) if names else ("Team White" if team == "w" else "Team Black"),
                "rating": {"rating": round(team_rating(ids)), "games": 0} if ids else None,
                "members": [{
                    "name": s.get("name") or "Seat",
                    "seat": s.get("seat"),
                    "bot": bool(s.get("bot")),
                    "avatar": avatar_id(row, s.get("user")),
                } for s in members],
            }
    else:
        for color, uid, name in (
            ("white", row["white_user"], row["white_name"]),
            ("black", row["black_user"], row["black_name"]),
        ):
            rating = None
            if uid:
                r = STORE.one("SELECT rating, games FROM ratings WHERE user_id=? AND tc=?",
                              (uid, tc_key(row["tc"])))
                rating = {"rating": round(r["rating"]), "games": r["games"]} if r else None
            players[color] = {"name": name, "rating": rating, "avatar": avatar_id(row, uid)}

    public_seats = [{
        "seat": s.get("seat"),
        "team": s.get("team"),
        "name": s.get("name") or "",
        "user": s.get("user"),
        "bot": bool(s.get("bot")),
        "avatar": avatar_id(row, s.get("user")),
    } for s in seats]

    return {
        "room": row["id"],
        "fen": row["fen"],
        "turn": "w" if board.turn == chess.WHITE else "b",
        "moves": ucis[since:],
        "move_times": [m.get("ms", 0) if isinstance(m, dict) else 0 for m in moves[since:]],
        "count": len(moves),
        "white": row["white_name"],
        "black": row["black_name"],
        "players": players,
        "status": status,
        "result": result,
        "reason": reason,
        "check": board.is_check(),
        "tc": row["tc"],
        "rated": bool(row["rated"]),
        "mode": mode,
        "seats": public_seats,
        "spectators": 0,
        "clocks": {"w": round(clock_w, 2), "b": round(clock_b, 2)},
        "clock": {"base": row["clock_base"], "inc": row["clock_inc"],
                  "moves": row["clock_moves"]},
        "last_move": ucis[-1] if ucis else "",
        "offer": row["offer"],
        "turn_started": row["turn_started"],
    }


def finish_game(row, result: str, reason: str):
    if row["status"] == "finished":
        return
    STORE.run(
        "UPDATE games SET status='finished', result=?, reason=?, last=?, deadline=0, offer='' WHERE id=?",
        (result, reason, time.time(), row["id"]),
    )
    if row["mode"] == "2v2" and row["rated"]:
        seats = seat_entries(row)
        white_ids = [s["user"] for s in seats if s.get("team") == "w" and s.get("user")]
        black_ids = [s["user"] for s in seats if s.get("team") == "b" and s.get("user")]
        if white_ids and black_ids:
            score = 0.5 if result == "1/2-1/2" else (1.0 if result == "1-0" else 0.0)
            apply_team_result(white_ids, black_ids, score)
        return
    if row["rated"] and row["white_user"] and row["black_user"] and tc_key(row["tc"]):
        score = 0.5 if result == "1/2-1/2" else (1.0 if result == "1-0" else 0.0)
        STORE.apply_result(tc_key(row["tc"]), row["white_user"], row["black_user"], score)


def sync_finish(row):
    """Materialise a board-decided result. Returns the (possibly) fresh row."""
    if row["status"] != "playing":
        return row
    board = chess.Board(row["fen"])
    outcome = board.outcome(claim_draw=True)
    if outcome:
        finish_game(row, outcome.result(), outcome.termination.name.lower())
        row = game_row(row["id"])
    return row


def check_clock(row):
    """Flag the side to move if its deadline passed. Returns fresh row."""
    if row["status"] != "playing" or row["clock_base"] <= 0 or row["deadline"] <= 0:
        return row
    now = time.time()
    if now < row["deadline"]:
        return row
    board = chess.Board(row["fen"])
    loser = "white" if board.turn == chess.WHITE else "black"
    winner = "black" if loser == "white" else "white"
    # If the side that still has time cannot possibly mate, the flag is a
    # draw (same rule as chess.com / FIDE 6.9).
    if board.has_insufficient_material(not board.turn):
        finish_game(row, "1/2-1/2", "timeout-insufficient")
        return game_row(row["id"])
    result = "1-0" if winner == "white" else "0-1"
    finish_game(row, result, "timeout")
    return game_row(row["id"])


def player_color(row, token: str):
    if token and hmac.compare_digest(token, row["white_token"]):
        return "w"
    if token and hmac.compare_digest(token, row["black_token"]):
        return "b"
    return seat_color(row, token)


def elapsed_ms(row) -> int:
    return max(0, int((time.time() - row["turn_started"]) * 1000)) if row["turn_started"] else 0


def wait_state(room: str, since: int, token: str, hold: float = 0.0):
    """Return game state as soon as there is news, or after \a hold seconds.

    Long polling. The point is fairness: the side to move is charged from the
    instant the opponent's move lands here, so it must learn about that move as
    fast as a round trip allows rather than at the next polling tick.
    """
    deadline = time.time() + hold
    while True:
        row = game_row(room)
        if row is None:
            return None
        row = check_clock(row)
        state = game_state(row, since)
        state["you"] = player_color(row, token) if token else ""
        fresh = row["status"] != "playing" or state["count"] > since
        if fresh or time.time() >= deadline:
            STORE.run("UPDATE games SET last=? WHERE id=?", (time.time(), row["id"]))
            return state
        time.sleep(0.05)


def make_move(row, token: str, uci: str):
    color = player_color(row, token)
    if not color:
        raise ValueError("bad token")
    if row["status"] != "playing":
        raise ValueError("game is not running")
    row = check_clock(row)
    if row["status"] != "playing":
        return row
    board = chess.Board(row["fen"])
    if color != ("w" if board.turn == chess.WHITE else "b"):
        raise ValueError("not your turn")
    try:
        move = chess.Move.from_uci(uci)
    except Exception:
        raise ValueError("bad move")
    if move not in board.legal_moves:
        raise ValueError("illegal move")

    ms = elapsed_ms(row)
    board.push(move)

    # clock accounting
    clock_w, clock_b = row["clock_w"], row["clock_b"]
    moves_to_go = row["moves_to_go"]
    deadline = 0.0
    if row["clock_base"] > 0:
        left = max(0.0, row["deadline"] - time.time())
        left += row["clock_inc"]
        if row["clock_moves"] > 0:
            moves_to_go -= 1
            if moves_to_go <= 0:
                left = row["clock_base"]
                moves_to_go = row["clock_moves"]
        if color == "w":
            clock_w = left
            clock_b = row["clock_b"]
        else:
            clock_b = left
            clock_w = row["clock_w"]
        deadline = time.time() + (clock_w if board.turn == chess.WHITE else clock_b)

    moves = json.loads(row["moves"])
    moves.append({"u": move.uci(), "ms": ms})
    flags = json.loads(row["flags"])
    fast = flags.get("fast_moves", 0) + (1 if ms < 150 else 0)
    flags["fast_moves"] = fast
    flags["last_ms"] = ms

    STORE.run(
        "UPDATE games SET fen=?, moves=?, clock_w=?, clock_b=?, moves_to_go=?, deadline=?, "
        "turn_started=?, offer='', flags=?, last=? WHERE id=?",
        (board.fen(), json.dumps(moves), clock_w, clock_b, moves_to_go, deadline,
         time.time(), json.dumps(flags), time.time(), row["id"]),
    )
    row = game_row(row["id"])
    return sync_finish(row)


def create_game(white_name, black_name, tc_name="", white_token=None, black_token=None,
                white_user=None, black_user=None, rated=False, status="waiting",
                mode="1v1", seats=None):
    tc = parse_tc(tc_name) if tc_name else None
    base = tc["base"] if tc else 0
    inc = tc["inc"] if tc else 0
    moves = tc["moves"] if tc else 0
    gid = new_game_id()
    while game_row(gid) is not None:
        gid = new_game_id()
    now = time.time()
    STORE.run(
        "INSERT INTO games(id, white_user, black_user, white_name, black_name, white_token, "
        "black_token, tc, rated, status, fen, clock_base, clock_inc, clock_moves, clock_w, clock_b, "
        "moves_to_go, deadline, turn_started, mode, seats, created, last) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (gid, white_user, black_user, white_name, black_name,
         white_token or secrets.token_urlsafe(18), black_token or secrets.token_urlsafe(18),
         tc_label(tc) if tc else "", 1 if rated else 0, status, chess.STARTING_FEN,
         base, inc, moves, base, base, moves, 0, 0, mode,
         json.dumps(seats or []), now, now),
    )
    return game_row(gid)


def start_game(row):
    now = time.time()
    board = chess.Board(row["fen"])
    deadline = now + (row["clock_base"] if row["clock_base"] > 0 and board.turn == chess.WHITE else 0)
    STORE.run(
        "UPDATE games SET status='playing', deadline=?, turn_started=?, last=? WHERE id=?",
        (deadline, now, now, row["id"]),
    )
    return game_row(row["id"])


# ---------------------------------------------------------------------------
# matchmaking
# ---------------------------------------------------------------------------

def pair_queue(user, tc_name: str):
    tc_name = tc_name.lower()
    if tc_name not in TCS:
        raise ValueError("unknown time control")
    now = time.time()
    STORE.run("DELETE FROM queue WHERE joined < ?", (now - QUEUE_TTL,))
    STORE.run("DELETE FROM queue WHERE user_id=?", (user["id"],))
    mine = STORE.rating_row(user["id"], tc_name)
    window = 120.0
    best = None
    for row in STORE.all("SELECT q.*, r.rating FROM queue q JOIN ratings r "
                         "ON r.user_id=q.user_id AND r.tc=q.tc WHERE q.tc=?", (tc_name,)):
        if abs(row["rating"] - mine["rating"]) <= window:
            best = row
            break
    if best is None:
        STORE.run("INSERT INTO queue(user_id, tc, joined) VALUES(?,?,?)",
                  (user["id"], tc_name, now))
        return {"status": "waiting", "tc": tc_name,
                "rating": round(mine["rating"]), "window": int(window)}

    opponent = STORE.user(best["user_id"])
    STORE.run("DELETE FROM queue WHERE user_id IN (?,?)", (user["id"], opponent["id"]))
    white, black = (user, opponent) if secrets.randbelow(2) == 0 else (opponent, user)
    row = create_game(white["username"], black["username"], tc_name, status="playing",
                      white_user=white["id"], black_user=black["id"], rated=True)
    STORE.run("UPDATE games SET deadline=?, turn_started=? WHERE id=?",
              (time.time() + row["clock_base"], time.time(), row["id"]))
    row = game_row(row["id"])
    STORE.run("INSERT OR REPLACE INTO assignments(user_id, game_id, token, color, ack) "
              "VALUES(?,?,?,?,0)", (white["id"], row["id"], row["white_token"], "w"))
    STORE.run("INSERT OR REPLACE INTO assignments(user_id, game_id, token, color, ack) "
              "VALUES(?,?,?,?,0)", (black["id"], row["id"], row["black_token"], "b"))
    mine = "w" if white["id"] == user["id"] else "b"
    return {"status": "matched", "room": row["id"], "tc": tc_name,
            "color": mine, "token": row["white_token"] if mine == "w" else row["black_token"],
            "state": game_state(row, 0)}


def join_team(user, row, wanted=None):
    """Seat a player in a 2v2 room; starts the game when all four seats fill."""
    if row is None or row["mode"] != "2v2":
        raise LookupError("room not found")
    if row["status"] != "waiting":
        raise ValueError("game already started")
    seats = seat_entries(row)
    if any(s.get("user") == user["id"] for s in seats):
        raise ValueError("you already have a seat in this room")
    taken = {s["seat"] for s in seats}
    free = [n for n in range(1, 5) if n not in taken]
    if wanted is not None and int(wanted) in free:
        seat_no = int(wanted)
    elif free:
        seat_no = free[0]
    else:
        raise ValueError("room is full")
    team = "w" if seat_no <= 2 else "b"
    token = secrets.token_urlsafe(18)
    seats.append({"seat": seat_no, "team": team, "user": user["id"],
                  "name": user["username"], "token": token, "bot": False})
    seats.sort(key=lambda s: s["seat"])
    all_human = len([s for s in seats if not s.get("bot")]) == 4
    status = "playing" if all_human else "waiting"
    STORE.run("UPDATE games SET seats=?, status=?, last=? WHERE id=?",
              (json.dumps(seats), status, time.time(), row["id"]))
    row = game_row(row["id"])
    if all_human:
        row = start_game(row)
    return row, token, seat_no, team


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    server_version = SERVER_NAME
    protocol_version = "HTTP/1.1"

    # -- plumbing --------------------------------------------------------
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")

    def body(self):
        length = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw or b"{}")
        except Exception:
            return {}

    def json(self, data, code=200):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.cors()
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def bearer(self):
        header = self.headers.get("Authorization", "")
        if header.lower().startswith("bearer "):
            return STORE.session_user(header[7:].strip())
        return None

    def query(self):
        return parse_qs(urlparse(self.path).query)

    def route(self):
        return urlparse(self.path).path.rstrip("/") or "/"

    def require_user(self):
        user = self.bearer()
        if user is None:
            self.json({"error": "login required"}, 401)
        return user

    def log_message(self, *args):
        pass

    # -- GET -------------------------------------------------------------
    def do_GET(self):
        path, q = self.route(), self.query()

        if path == "/api/health":
            self.json({"ok": True, "name": "trident-arena",
                       "rooms": STORE.one("SELECT COUNT(*) c FROM games WHERE status='playing'")["c"],
                       "queued": STORE.one("SELECT COUNT(*) c FROM queue")["c"]})
            return

        if path == "/api/state":
            since = int((q.get("since") or ["0"])[0] or 0)
            token = (q.get("token") or [""])[0]
            hold = min(20.0, max(0.0, float((q.get("wait") or ["0"])[0] or 0)))
            state = wait_state((q.get("room") or [""])[0], since, token, hold)
            if state is None:
                self.json({"error": "room not found"}, 404)
                return
            self.json(state)
            return

        if path == "/api/leaderboard":
            tc = (q.get("tc") or ["blitz"])[0].lower()
            limit = min(100, max(1, int((q.get("limit") or ["50"])[0] or 50)))
            rows = STORE.all(
                "SELECT u.username, u.avatar_updated, r.rating, r.games, r.wins, r.losses, r.draws "
                "FROM ratings r JOIN users u ON u.id=r.user_id "
                "WHERE r.tc=? AND r.games>0 AND u.banned=0 ORDER BY r.rating DESC LIMIT ?",
                (tc, limit))
            self.json({"tc": tc, "players": [
                {"name": r["username"], "rating": round(r["rating"]), "games": r["games"],
                 "wins": r["wins"], "losses": r["losses"], "draws": r["draws"],
                 "avatar": {"updated": r["avatar_updated"] or 0}}
                for r in rows]})
            return

        if path == "/api/games/live":
            rows = STORE.all("SELECT * FROM games WHERE status='playing' ORDER BY last DESC LIMIT 50")
            self.json({"games": [{
                "room": r["id"], "white": r["white_name"], "black": r["black_name"],
                "tc": r["tc"], "moves": len(json.loads(r["moves"])), "count": len(json.loads(r["moves"])),
            } for r in rows]})
            return

        if path == "/api/chat":
            room = (q.get("room") or [""])[0].upper()
            since = int((q.get("since") or ["0"])[0] or 0)
            rows = STORE.all("SELECT * FROM chat WHERE game_id=? AND id>? ORDER BY id LIMIT 200",
                             (room, since))
            self.json({"messages": [{"id": r["id"], "name": r["name"], "text": r["text"],
                                     "ts": r["ts"]} for r in rows]})
            return

        if path == "/api/my-games":
            user = self.require_user()
            if user is None:
                return
            rows = STORE.all("SELECT * FROM games WHERE status='playing' ORDER BY last DESC LIMIT 20")
            games = []
            for row in rows:
                entry = None
                if row["mode"] == "2v2":
                    for seat in seat_entries(row):
                        if seat.get("user") == user["id"]:
                            entry = {"room": row["id"], "tc": row["tc"], "mode": "2v2",
                                     "color": seat.get("team") or "w",
                                     "seat": seat.get("seat"),
                                     "opponent": row["black_name"] if seat.get("team") == "w"
                                                 else row["white_name"],
                                     "moves": len(json.loads(row["moves"]))}
                            break
                else:
                    if row["white_user"] == user["id"]:
                        entry = {"room": row["id"], "tc": row["tc"], "mode": "1v1",
                                 "color": "w", "opponent": row["black_name"],
                                 "moves": len(json.loads(row["moves"]))}
                    elif row["black_user"] == user["id"]:
                        entry = {"room": row["id"], "tc": row["tc"], "mode": "1v1",
                                 "color": "b", "opponent": row["white_name"],
                                 "moves": len(json.loads(row["moves"]))}
                if entry is not None:
                    games.append(entry)
            self.json({"games": games})
            return

        if path == "/api/queue":
            user = self.require_user()
            if user is None:
                return
            assignment = STORE.one("SELECT * FROM assignments WHERE user_id=?", (user["id"],))
            if assignment is None:
                waiting = STORE.one("SELECT * FROM queue WHERE user_id=?", (user["id"],))
                self.json({"status": "waiting" if waiting else "idle"})
                return
            row = game_row(assignment["game_id"])
            self.json({"status": "matched", "room": row["id"], "tc": row["tc"],
                       "color": assignment["color"], "token": assignment["token"],
                       "state": game_state(row, 0)})
            return

        if path == "/api/avatar" or path.startswith("/api/avatar/"):
            key = path[len("/api/avatar/"):] if path.startswith("/api/avatar/") else \
                (q.get("user") or [""])[0]
            user = None
            if key:
                user = STORE.user_by_name(key) or (STORE.user(int(key)) if key.isdigit() else None)
            elif self.bearer() is not None:
                user = self.bearer()
            if user is None:
                self.json({"error": "no such player"}, 404)
                return
            if user["avatar"]:
                raw, mime = user["avatar"], user["avatar_mime"] or "image/png"
            else:
                raw, mime = avatar_svg(user["username"]), "image/svg+xml"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "public, max-age=300")
            self.cors()
            self.end_headers()
            self.wfile.write(raw)
            return

        if path == "/api/catalog":
            refresh_catalog()
            self.json({"engines": CATALOG})
            return

        if path == "/api/me":
            user = self.require_user()
            if user is None:
                return
            ratings = {}
            for r in STORE.all("SELECT * FROM ratings WHERE user_id=?", (user["id"],)):
                ratings[r["tc"]] = {"rating": round(r["rating"]), "games": r["games"],
                                    "wins": r["wins"], "losses": r["losses"], "draws": r["draws"]}
            self.json({"user": {"id": user["id"], "name": user["username"],
                                "avatar": {"updated": user["avatar_updated"] or 0},
                                "ratings": ratings}})
            return

        self.json({"error": "not found"}, 404)

    # -- POST ------------------------------------------------------------
    def do_POST(self):
        path = self.route()
        body = self.body()

        if path == "/api/register":
            name = clean_name(body.get("username") or "")
            pw = str(body.get("password") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{2,20}", body.get("username") or "") or name == "Guest":
                self.json({"error": "choose a name: 2-20 letters, digits, _ or -"}, 400)
                return
            if len(pw) < 8:
                self.json({"error": "password must be at least 8 characters"}, 400)
                return
            user = STORE.create_user(name, pw)
            if user is None:
                self.json({"error": "that name is taken"}, 409)
                return
            self.json({"token": STORE.new_session(user["id"]),
                       "user": {"id": user["id"], "name": user["username"]}})
            return

        if path == "/api/login":
            ip = self.headers.get("X-Real-IP") or self.client_address[0]
            if not login_allowed(ip):
                self.json({"error": "too many attempts, wait a few minutes"}, 429)
                return
            user = STORE.user_by_name(str(body.get("username") or ""))
            if not STORE.check_password(user, str(body.get("password") or "")):
                note_login_failure(ip)
                self.json({"error": "wrong name or password"}, 401)
                return
            if user["banned"]:
                self.json({"error": "this account is suspended"}, 403)
                return
            LOGIN_FAILS.pop(ip, None)
            self.json({"token": STORE.new_session(user["id"]),
                       "user": {"id": user["id"], "name": user["username"]}})
            return

        if path == "/api/logout":
            header = self.headers.get("Authorization", "")
            if header.lower().startswith("bearer "):
                STORE.run("DELETE FROM sessions WHERE token=?", (header[7:].strip(),))
            self.json({"ok": True})
            return

        if path == "/api/queue":
            user = self.require_user()
            if user is None:
                return
            try:
                self.json(pair_queue(user, str(body.get("tc") or "")))
            except ValueError as exc:
                self.json({"error": str(exc)}, 400)
            return

        if path == "/api/match/ack":
            user = self.require_user()
            if user is None:
                return
            STORE.run("DELETE FROM assignments WHERE user_id=?", (user["id"],))
            self.json({"ok": True})
            return

        if path == "/api/avatar":
            user = self.require_user()
            if user is None:
                return
            data = str(body.get("image") or "")
            if "," in data and data.strip().startswith("data:"):
                data = data.split(",", 1)[1]
            try:
                import base64
                raw = base64.b64decode(data, validate=True)
            except Exception:
                self.json({"error": "image must be base64"}, 400)
                return
            if len(raw) > 300_000:
                self.json({"error": "image too large (max 300 KB)"}, 413)
                return
            mime = ""
            if raw.startswith(b"\x89PNG\r\n\x1a\n"):
                mime = "image/png"
            elif raw.startswith(b"\xff\xd8\xff"):
                mime = "image/jpeg"
            elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                mime = "image/webp"
            if not mime:
                self.json({"error": "only PNG, JPEG or WebP"}, 400)
                return
            now = time.time()
            STORE.run("UPDATE users SET avatar=?, avatar_mime=?, avatar_updated=? WHERE id=?",
                      (raw, mime, now, user["id"]))
            self.json({"ok": True, "avatar": {"updated": now}})
            return

        if path == "/api/room2v2":
            user = self.require_user()
            if user is None:
                return
            tc_name = str(body.get("tc") or "blitz")
            if parse_tc(tc_name) is None:
                self.json({"error": "unknown time control"}, 400)
                return
            fill = bool(body.get("bots"))
            t1 = secrets.token_urlsafe(18)
            seats = [{"seat": 1, "team": "w", "user": user["id"],
                      "name": user["username"], "token": t1, "bot": False}]
            bot_tokens = []
            if fill:
                for number, team in ((2, "w"), (3, "b"), (4, "b")):
                    tok = secrets.token_urlsafe(18)
                    seats.append({"seat": number, "team": team, "user": None,
                                  "name": f"Bot {number}", "token": tok, "bot": True})
                    bot_tokens.append(tok)
            row = create_game(user["username"], "", tc_name,
                              mode="2v2", seats=seats, rated=not fill,
                              white_user=user["id"] if fill else None,
                              status="playing" if fill else "waiting")
            if fill:
                row = start_game(row)
            self.json({"room": row["id"], "token": t1, "seat": 1, "color": "w",
                       "bot_tokens": bot_tokens,
                       "state": game_state(row, 0)})
            return

        if path == "/api/join2v2":
            user = self.require_user()
            if user is None:
                return
            row = game_row(str(body.get("room") or ""))
            if row is None or row["mode"] != "2v2":
                self.json({"error": "room not found"}, 404)
                return
            try:
                row, token, seat_no, team = join_team(user, row, body.get("seat"))
            except LookupError:
                self.json({"error": "room not found"}, 404)
                return
            except ValueError as exc:
                self.json({"error": str(exc)}, 409)
                return
            state = game_state(row, 0)
            state["you"] = team
            self.json({"room": row["id"], "token": token, "seat": seat_no,
                       "color": team, "state": state})
            return

        if path == "/api/start2v2":
            user = self.require_user()
            if user is None:
                return
            row = game_row(str(body.get("room") or ""))
            if row is None or row["mode"] != "2v2":
                self.json({"error": "room not found"}, 404)
                return
            seats = seat_entries(row)
            if not any(s.get("user") == user["id"] for s in seats):
                self.json({"error": "not your room"}, 403)
                return
            if row["status"] != "waiting":
                self.json({"error": "already started"}, 409)
                return
            # Bathroom rule: start anyway, filling missing seats with bots.
            tokens = []
            taken = {s["seat"] for s in seats}
            for seat_no in range(1, 5):
                if seat_no in taken:
                    continue
                team = "w" if seat_no <= 2 else "b"
                tok = secrets.token_urlsafe(18)
                seats.append({"seat": seat_no, "team": team, "user": None,
                              "name": f"Bot {seat_no}", "token": tok, "bot": True})
                tokens.append(tok)
            seats.sort(key=lambda s: s["seat"])
            STORE.run("UPDATE games SET seats=?, rated=0 WHERE id=?",
                      (json.dumps(seats), row["id"]))
            row = start_game(game_row(row["id"]))
            self.json({"ok": True, "bot_tokens": tokens, "state": game_state(row, 0)})
            return

        if path == "/api/room":
            user = self.require_user()
            if user is None:
                return
            name = user["username"]
            color = "b" if body.get("color") == "b" else "w"
            tc_name = str(body.get("tc") or "")
            rated = parse_tc(tc_name) is not None
            if color == "w":
                row = create_game(name, "", tc_name, white_user=user["id"],
                                  rated=rated, status="waiting")
                token = row["white_token"]
            else:
                row = create_game("", name, tc_name, black_user=user["id"],
                                  rated=rated, status="waiting")
                token = row["black_token"]
            self.json({"room": row["id"], "token": token, "color": color,
                       "state": game_state(row, 0)})
            return

        if path == "/api/resume":
            user = self.require_user()
            if user is None:
                return
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            token, color = "", ""
            if row["mode"] == "2v2":
                for seat in seat_entries(row):
                    if seat.get("user") == user["id"]:
                        token, color = seat.get("token") or "", seat.get("team") or ""
                        break
            elif row["white_user"] == user["id"]:
                token, color = row["white_token"], "w"
            elif row["black_user"] == user["id"]:
                token, color = row["black_token"], "b"
            if not token:
                self.json({"error": "you are not seated in that game"}, 403)
                return
            state = game_state(row, 0)
            state["you"] = color
            self.json({"room": row["id"], "token": token, "color": color,
                       "mode": row["mode"] or "1v1", "tc": row["tc"], "state": state})
            return

        if path == "/api/join":
            user = self.require_user()
            if user is None:
                return
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            if row["mode"] == "2v2":
                try:
                    row, token, seat_no, team = join_team(user, row, body.get("seat"))
                except ValueError as exc:
                    self.json({"error": str(exc)}, 409)
                    return
                state = game_state(row, 0)
                state["you"] = team
                self.json({"room": row["id"], "token": token, "seat": seat_no,
                           "color": team, "state": state})
                return
            name = user["username"]
            if row["status"] != "waiting":
                self.json({"error": "room is not joinable"}, 409)
                return
            if not row["white_name"]:
                STORE.run("UPDATE games SET white_name=?, white_user=? WHERE id=?",
                          (name, user["id"], row["id"]))
                token, color = row["white_token"], "w"
            elif not row["black_name"]:
                STORE.run("UPDATE games SET black_name=?, black_user=? WHERE id=?",
                          (name, user["id"], row["id"]))
                token, color = row["black_token"], "b"
            else:
                self.json({"error": "room is full"}, 409)
                return
            row = start_game(game_row(row["id"]))
            state = game_state(row, 0)
            state["you"] = color
            self.json({"room": row["id"], "token": token, "color": color, "state": state})
            return

        if path == "/api/move":
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            try:
                row = make_move(row, str(body.get("token") or ""), str(body.get("uci") or ""))
            except ValueError as exc:
                self.json({"error": str(exc)}, 400)
                return
            state = game_state(row)
            state["you"] = player_color(row, str(body.get("token") or ""))
            self.json(state)
            return

        if path == "/api/end":
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            if not player_color(row, str(body.get("token") or "")):
                self.json({"error": "bad token"}, 400)
                return
            result = str(body.get("result") or "*")[:8]
            if result in ("1-0", "0-1", "1/2-1/2"):
                finish_game(row, result, "agreed")
            self.json({"ok": True, "room": row["id"], "result": result})
            return

        if path in ("/api/resign", "/api/abort"):
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            color = player_color(row, str(body.get("token") or ""))
            if not color:
                self.json({"error": "bad token"}, 400)
                return
            if row["status"] != "playing":
                self.json({"error": "game is not running"}, 409)
                return
            if path == "/api/abort" and len(json.loads(row["moves"])) < 2:
                finish_game(row, "*", "aborted")
            else:
                finish_game(row, "0-1" if color == "w" else "1-0", "resign")
            self.json({"ok": True, "state": game_state(game_row(row["id"]))})
            return

        if path == "/api/draw":
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            color = player_color(row, str(body.get("token") or ""))
            if not color:
                self.json({"error": "bad token"}, 400)
                return
            action = str(body.get("action") or "offer")
            if action == "offer":
                STORE.run("UPDATE games SET offer=? WHERE id=?", (color, row["id"]))
            elif action == "accept":
                if row["offer"] and row["offer"] != color:
                    finish_game(row, "1/2-1/2", "agreed")
            elif action == "decline":
                STORE.run("UPDATE games SET offer='' WHERE id=?", (row["id"],))
            self.json({"ok": True, "state": game_state(game_row(row["id"]))})
            return

        if path == "/api/chat":
            row = game_row(str(body.get("room") or ""))
            if row is None:
                self.json({"error": "room not found"}, 404)
                return
            color = player_color(row, str(body.get("token") or ""))
            if not color:
                self.json({"error": "join the game to chat"}, 403)
                return
            last = STORE.one("SELECT ts FROM chat WHERE game_id=? AND name=? "
                             "ORDER BY id DESC LIMIT 1", (row["id"],
                                                          row["white_name"] if color == "w"
                                                          else row["black_name"]))
            if last is not None and time.time() - last["ts"] < 1.0:
                self.json({"error": "slow down"}, 429)
                return
            text = clean_chat(str(body.get("text") or ""))
            if not text:
                self.json({"error": "empty message"}, 400)
                return
            name = row["white_name"] if color == "w" else row["black_name"]
            STORE.run("INSERT INTO chat(game_id, user_id, name, text, ts) VALUES(?,?,?,?,?)",
                      (row["id"], None, name, text, time.time()))
            self.json({"ok": True})
            return

        if path == "/api/report":
            user = self.bearer()
            row = game_row(str(body.get("room") or ""))
            color = player_color(row, str(body.get("token") or "")) if row else ""
            target_id = None
            if row is not None:
                if color == "w":
                    target_id = row["black_user"]
                elif color == "b":
                    target_id = row["white_user"]
            reason = str(body.get("reason") or "")[:500]
            if not reason:
                self.json({"error": "give a reason"}, 400)
                return
            STORE.run("INSERT INTO reports(reporter_id, target_id, game_id, reason, created) "
                      "VALUES(?,?,?,?,?)",
                      (user["id"] if user else None, target_id,
                       row["id"] if row else None, reason, time.time()))
            self.json({"ok": True, "note": "reports are reviewed; thank you"})
            return

        if path == "/collect":
            record = {"received": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                      "game": body}
            try:
                if GAMES_PATH:
                    with open(GAMES_PATH, "a") as fh:
                        fh.write(json.dumps(record) + "\n")
                else:
                    print(json.dumps(record))
            except Exception as exc:
                self.json({"error": str(exc)}, 500)
                return
            self.json({"ok": True})
            return

        self.json({"error": "not found"}, 404)

    # -- DELETE ----------------------------------------------------------
    def do_DELETE(self):
        if self.route() == "/api/queue":
            user = self.require_user()
            if user is None:
                return
            STORE.run("DELETE FROM queue WHERE user_id=?", (user["id"],))
            self.json({"ok": True})
            return
        self.json({"error": "not found"}, 404)


# ---------------------------------------------------------------------------
# background sweeper
# ---------------------------------------------------------------------------

def sweeper(stop: threading.Event):
    while not stop.wait(2.0):
        try:
            now = time.time()
            STORE.run("DELETE FROM queue WHERE joined < ?", (now - QUEUE_TTL,))
            STORE.run("DELETE FROM sessions WHERE created < ?", (now - SESSION_TTL,))
            for row in STORE.all("SELECT * FROM games WHERE status='playing' AND deadline>0"):
                if now >= row["deadline"]:
                    check_clock(row)
            STORE.run("DELETE FROM games WHERE status='finished' AND last < ?",
                      (now - GAME_IDLE_TTL,))
        except Exception as exc:  # never let the sweeper die
            print("sweeper error:", exc, file=sys.stderr)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

CATALOG: list = []
CATALOG_PATH = ""
CATALOG_MTIME = 0.0
GAMES_PATH = ""
LOGIN_FAILS: dict = {}


def load_catalog(path: str):
    global CATALOG, CATALOG_PATH, CATALOG_MTIME
    CATALOG_PATH = path
    try:
        CATALOG_MTIME = os.stat(path).st_mtime
        with open(path) as fh:
            data = json.load(fh)
        CATALOG = data.get("engines", data) if isinstance(data, dict) else data
    except FileNotFoundError:
        CATALOG = []
    except Exception as exc:
        print("catalog error:", exc, file=sys.stderr)
        CATALOG = []


def refresh_catalog():
    """Pick up an edited catalog without restarting the service."""
    if not CATALOG_PATH:
        return
    try:
        if os.stat(CATALOG_PATH).st_mtime != CATALOG_MTIME:
            load_catalog(CATALOG_PATH)
    except OSError:
        pass


def login_allowed(ip: str) -> bool:
    now = time.time()
    count, since = LOGIN_FAILS.get(ip, (0, now))
    if now - since > 300:
        count, since = 0, now
    if count >= 10:
        LOGIN_FAILS[ip] = (count, since)
        return False
    LOGIN_FAILS[ip] = (count, since)
    return True


def note_login_failure(ip: str):
    count, since = LOGIN_FAILS.get(ip, (0, time.time()))
    LOGIN_FAILS[ip] = (count + 1, since)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--db", default="arena.db")
    ap.add_argument("--catalog", default="")
    ap.add_argument("--games", default="")
    args = ap.parse_args()

    global STORE, GAMES_PATH
    GAMES_PATH = args.games
    if args.catalog:
        load_catalog(args.catalog)
    STORE = Store(args.db)

    stop = threading.Event()
    threading.Thread(target=sweeper, args=(stop,), daemon=True).start()

    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    print(f"Trident Arena on http://{args.host}:{args.port}/ db={args.db}", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == "__main__":
    main()

"""The parts of the Lichess Bot API that Trident uses."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

import requests

log = logging.getLogger("trident.lichess")
USER_AGENT = "trident-bot/1.0"


class LichessError(Exception):
    def __init__(self, status: int, body: str = ""):
        super().__init__(f"Lichess HTTP {status}: {body[:200]}")
        self.status = status
        self.body = body


class LichessAuthError(LichessError):
    pass


class Lichess:
    def __init__(self, token: str, base: str = "https://lichess.org"):
        self.token = token
        self.base = base.rstrip("/")
        self.username = ""
        self._open: List[Tuple[threading.Event, requests.Response]] = []
        self._open_lock = threading.Lock()
        self._chat_blocked_until = 0.0

    def _headers(self, ndjson: bool = False) -> Dict[str, str]:
        headers = {"Authorization": f"Bearer {self.token}", "User-Agent": USER_AGENT}
        if ndjson:
            headers["Accept"] = "application/x-ndjson"
        return headers

    def _request(self, method: str, path: str, *, data: Optional[Dict[str, Any]] = None,
                 timeout: float = 15.0, retries: int = 3) -> requests.Response:
        url = self.base + path
        for attempt in range(retries + 1):
            try:
                r = requests.request(method, url, headers=self._headers(), data=data, timeout=timeout)
            except requests.RequestException:
                if attempt >= retries:
                    raise
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 429:
                # Lichess asks clients to wait a full minute after a 429.
                if attempt >= retries:
                    raise LichessError(429, r.text)
                log.warning("Lichess rate limit on %s: waiting 60 s", path)
                time.sleep(60.0)
                continue
            if r.status_code in (401, 403):
                raise LichessAuthError(r.status_code, r.text)
            if r.status_code >= 500 and attempt < retries:
                time.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise LichessError(r.status_code, r.text)
            return r
        raise LichessError(0, "request failed")

    # -- account ------------------------------------------------------------------------------
    def account(self) -> Dict[str, Any]:
        data = self._request("GET", "/api/account").json()
        self.username = str(data.get("username") or "")
        return data

    def online_bots(self, nb: int = 100) -> List[Dict[str, Any]]:
        """Online bots, from the public NDJSON stream."""
        r = requests.get(f"{self.base}/api/bot/online", params={"nb": nb},
                         headers=self._headers(ndjson=True), stream=True, timeout=(10, 20))
        if r.status_code >= 400:
            raise LichessError(r.status_code, r.text)
        bots = []
        try:
            for line in r.iter_lines(decode_unicode=True):
                if line and line.strip():
                    try:
                        bots.append(json.loads(line))
                    except ValueError:
                        continue
        finally:
            r.close()
        return bots

    def playing(self) -> List[Dict[str, Any]]:
        """Ongoing games, with isMyTurn (used to check in on correspondence games)."""
        return list(self._request("GET", "/api/account/playing", retries=1).json().get("nowPlaying") or [])

    def recent_games(self, max_games: int = 100) -> List[Dict[str, Any]]:
        """The most recent games of this account (all speeds, rated and casual), newest first."""
        r = requests.get(f"{self.base}/api/games/user/{self.username}",
                         params={"max": max_games, "ongoing": "false"},
                         headers=self._headers(ndjson=True), timeout=(10, 30))
        if r.status_code in (401, 403):
            raise LichessAuthError(r.status_code, r.text)
        if r.status_code >= 400:
            raise LichessError(r.status_code, r.text)
        games: List[Dict[str, Any]] = []
        for line in r.iter_lines(decode_unicode=True):
            if line and line.strip():
                try:
                    games.append(json.loads(line))
                except ValueError:
                    continue
        return games

    def export_game(self, game_id: str) -> str:
        """The finished game as PGN text (public endpoint, token still sent)."""
        return self._request("GET", f"/game/export/{game_id}", timeout=20.0, retries=2).text

    def upgrade_to_bot(self) -> None:
        self._request("POST", "/api/bot/account/upgrade", data={}, retries=0)

    # -- challenges ---------------------------------------------------------------------------
    def accept(self, challenge_id: str) -> None:
        self._request("POST", f"/api/challenge/{challenge_id}/accept")

    def decline(self, challenge_id: str, reason: str = "generic") -> None:
        self._request("POST", f"/api/challenge/{challenge_id}/decline", data={"reason": reason})

    def create_open_challenge(self, form: Dict[str, str]) -> Dict[str, Any]:
        """Post a public challenge anyone may accept. Returns its id/url."""
        return self._request("POST", "/api/challenge/open", data=form).json()

    def cancel_challenge(self, challenge_id: str) -> None:
        """Cancel a challenge we sent. Also aborts the game if it was accepted but not yet played."""
        self._request("POST", f"/api/challenge/{challenge_id}/cancel", retries=0)

    # -- a game -------------------------------------------------------------------------------
    def move(self, game_id: str, uci: str) -> None:
        self._request("POST", f"/api/bot/game/{game_id}/move/{uci}", retries=2)

    def resign(self, game_id: str) -> None:
        self._request("POST", f"/api/bot/game/{game_id}/resign", retries=1)

    def abort(self, game_id: str) -> None:
        self._request("POST", f"/api/bot/game/{game_id}/abort", retries=1)

    def claim_victory(self, game_id: str) -> None:
        self._request("POST", f"/api/bot/game/{game_id}/claim-victory", retries=1)

    def takeback(self, game_id: str, accept: bool) -> None:
        self._request("POST", f"/api/bot/game/{game_id}/takeback/{'yes' if accept else 'no'}", retries=1)

    def challenge_stream(self, username: str, form: Dict[str, str], stop: threading.Event,
                         read_timeout: float = 120.0) -> requests.Response:
        """Challenge a player, keeping the challenge alive until they answer or the stream closes."""
        data = dict(form)
        data["keepAliveStream"] = "true"
        url = f"{self.base}/api/challenge/{username}"
        # Lichess rejects this endpoint unless the request accepts JSON, even though
        # keepAliveStream makes the response itself an NDJSON stream.
        headers = self._headers()
        headers["Accept"] = "application/json"
        r = requests.post(url, headers=headers, data=data, stream=True,
                          timeout=(10, read_timeout))
        if r.status_code in (401, 403):
            raise LichessAuthError(r.status_code, r.text)
        if r.status_code >= 400:
            raise LichessError(r.status_code, r.text)
        with self._open_lock:
            self._open.append((stop, r))
        return r

    def chat(self, game_id: str, text: str, room: str = "player") -> bool:
        """Post one chat line. Never retries: a late line is worse than no line."""
        if time.monotonic() < self._chat_blocked_until:
            return False
        try:
            self._request("POST", f"/api/bot/game/{game_id}/chat", data={"room": room, "text": text},
                          timeout=10.0, retries=0)
            return True
        except LichessError as e:
            if e.status == 429:
                self._chat_blocked_until = time.monotonic() + 60.0
            log.info("chat line not sent: %s", e)
        except requests.RequestException as e:
            log.info("chat line not sent: %s", e)
        return False

    # -- streams ------------------------------------------------------------------------------
    def close_streams(self) -> None:
        with self._open_lock:
            streams, self._open = self._open, []
        for _stop, r in streams:
            try:
                r.close()
            except Exception:
                pass

    def close_stream_for(self, stop: threading.Event) -> None:
        """Close the streams read for this stop event (one game), so a blocked read ends now."""
        with self._open_lock:
            mine = [(s, r) for s, r in self._open if s is stop]
            self._open = [(s, r) for s, r in self._open if s is not stop]
        for _stop, r in mine:
            try:
                r.close()
            except Exception:
                pass

    def _stream(self, path: str, stop: threading.Event, read_timeout: float) -> Iterable[Dict[str, Any]]:
        """NDJSON objects until stop is set; reconnects with backoff when the connection drops."""
        url = self.base + path
        backoff = 2.0
        while not stop.is_set():
            r = None
            try:
                r = requests.get(url, headers=self._headers(ndjson=True), stream=True, timeout=(10, read_timeout))
                if r.status_code in (401, 403):
                    raise LichessAuthError(r.status_code, r.text)
                if r.status_code == 429:
                    log.warning("Lichess rate limit on %s: waiting 60 s", path)
                    r.close()
                    if stop.wait(60.0):
                        return
                    continue
                if r.status_code == 404:
                    return
                if r.status_code >= 400:
                    raise LichessError(r.status_code, r.text)
                with self._open_lock:
                    self._open.append((stop, r))
                backoff = 2.0
                for line in r.iter_lines(decode_unicode=True):
                    if stop.is_set():
                        return
                    if not line or not line.strip():
                        continue                      # keep-alive
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        log.debug("unreadable stream line: %r", line[:120])
                if stop.is_set():
                    return
                log.info("stream %s closed; reconnecting", path)
            except LichessAuthError:
                raise
            except Exception as e:
                if stop.is_set():
                    return
                log.warning("stream %s: %s", path, e)
            finally:
                if r is not None:
                    with self._open_lock:
                        self._open = [(s, o) for s, o in self._open if o is not r]
                    try:
                        r.close()
                    except Exception:
                        pass
            if stop.wait(backoff):
                return
            backoff = min(backoff * 2.0, 60.0)

    def stream_events(self, stop: threading.Event) -> Iterable[Dict[str, Any]]:
        return self._stream("/api/stream/event", stop, read_timeout=20.0)       # keep-alive every 7 s

    def stream_game(self, game_id: str, stop: threading.Event) -> Iterable[Dict[str, Any]]:
        return self._stream(f"/api/bot/game/stream/{game_id}", stop, read_timeout=70.0)

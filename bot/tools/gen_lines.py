#!/usr/bin/env python3
"""Record a large bank of Trident chat lines with the AI, ahead of time.

Trident's lines used to be written by hand (a few per situation) and, for chat, by asking the AI
*while the game is running* -- which can take seconds. This script asks the AI once, offline, for
thousands of lines and records them in ``trident_bot/lines_bank.json``. At game time a line is
picked instantly from that bank.

    python tools/gen_lines.py                 # top up every category to its target
    python tools/gen_lines.py --only chat_reply,quiet --target-scale 2
    python tools/gen_lines.py --dry-run       # show the plan, call nothing

The API key and model come from ``NVIDIA_API_KEY`` / ``NVIDIA_MODEL`` (or the bot's ``.env``).
Generation is resumable: lines already in the bank are kept, and only the shortfall is generated.
Every line is checked with the same rules the tests use (length, Lichess's flagged words, known
placeholders, no duplicates), and lines that fail are dropped rather than recorded.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import random
import re
import string
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from trident_bot.lines import CURATED, PLACEHOLDERS, load_bank, BANK_FILE  # noqa: E402
from trident_bot.talk import NVIDIA_URL, PERSONA  # noqa: E402
from trident_bot.wordfilter import is_clean, flagged  # noqa: E402

SAMPLE = {"name": "Magnus", "move": "Nxe5", "their": "e4", "piece": "knight",
          "promo": "queen", "mate": "4"}

# category -> (how many lines we want, placeholders the line may use, must contain, never contain)
# "must" is checked on the raw line; "never" keeps a pool usable in situations without that value.
PLAN: Dict[str, tuple] = {
    "greeting":           (80,  {"name"}, set(), set()),
    "greeting_again":     (50,  {"name"}, set(), set()),
    "opening":            (130, {"move"}, set(), set()),
    "quiet":              (160, {"move"}, set(), set()),
    "capture":            (100, {"move", "piece"}, set(), set()),
    "check":              (100, {"move"}, set(), set()),
    "castle":             (50,  {"move"}, set(), set()),
    "promote":            (50,  {"promo"}, set(), set()),
    "opp_blunder":        (100, set(), set(), set()),
    "opp_slip":           (80,  set(), set(), set()),
    "opp_good":           (80,  set(), set(), set()),
    "mate_found":         (60,  {"mate"}, set(), set()),
    "mate_soon":          (60,  set(), set(), set()),
    "opp_has_mate":       (60,  set(), set(), set()),
    "winning":            (90,  set(), set(), set()),
    "crushing":           (90,  set(), set(), set()),
    "losing":             (90,  set(), set(), set()),
    "endgame":            (80,  set(), set(), set()),
    "opp_low_time":       (60,  set(), set(), set()),
    "self_low_time":      (60,  set(), set(), set()),
    "idle_first":         (50,  set(), set(), set()),
    "idle_short":         (60,  set(), set(), set()),
    "idle_long":          (60,  set(), set(), set()),
    "idle_very_long":     (60,  set(), set(), set()),
    "draw_offer":         (60,  set(), set(), set()),
    "takeback":           (50,  set(), set(), set()),
    "win":                (80,  set(), set(), set()),
    "win_resign":         (50,  set(), set(), set()),
    "win_timeout":        (50,  set(), set(), set()),
    "loss":               (80,  set(), set(), set()),
    "draw":               (60,  set(), set(), set()),
    "aborted":            (40,  set(), set(), set()),
    "opp_left":           (40,  set(), set(), set()),
    "goodbye":            (40,  set(), set(), set()),
    "chat_reply":         (600, {"name"}, set(), set()),
    "reply_gl":           (60,  {"name"}, set(), set()),
    "reply_gg":           (60,  {"name"}, set(), set()),
    "reply_hi":           (60,  {"name"}, set(), set()),
    "reply_ty":           (60,  {"name"}, set(), set()),
    "reply_stockfish":    (40,  set(), {"spear the fish", "blub"}, set()),
}

# When the category fires, in one or two sentences for the model.
WHEN = {
    "greeting": "the very first message of a game, right after it starts",
    "greeting_again": "the first message when the same opponent starts another game",
    "opening": "after one of Trident's own moves in the first few moves of the game",
    "quiet": "after one of Trident's ordinary moves in the middlegame",
    "capture": "right after Trident captured one of the opponent's pieces",
    "check": "right after one of Trident's moves gave check",
    "castle": "right after Trident castled",
    "promote": "right after one of Trident's pawns promoted",
    "opp_blunder": "the opponent just made a big mistake (their move lost a lot of material or the game)",
    "opp_slip": "the opponent just made a small mistake",
    "opp_good": "the opponent just found a genuinely strong move",
    "mate_found": "Trident has a forced checkmate and knows how many moves it needs",
    "mate_soon": "Trident is very close to checkmate",
    "opp_has_mate": "the opponent has a forced checkmate against Trident",
    "winning": "Trident is clearly winning (a piece or more ahead)",
    "crushing": "Trident is completely winning and the game is nearly over",
    "losing": "Trident is clearly losing but plays on politely",
    "endgame": "the game has reached an endgame with few pieces",
    "opp_low_time": "the opponent is nearly out of time on the clock",
    "self_low_time": "Trident itself is nearly out of time",
    "idle_first": "the opponent is taking a long time over their first move",
    "idle_short": "the opponent is thinking for a while",
    "idle_long": "the opponent has been thinking for a long time",
    "idle_very_long": "the opponent has been thinking for a very long time",
    "draw_offer": "the opponent offered a draw",
    "takeback": "the opponent asked to take back a move",
    "win": "Trident just won the game (general result message)",
    "win_resign": "the opponent just resigned and Trident won",
    "win_timeout": "the opponent just ran out of time and Trident won",
    "loss": "Trident just lost the game, graciously",
    "draw": "the game just ended in a draw",
    "aborted": "the game was aborted before it really began",
    "opp_left": "the opponent left or disconnected and Trident is claiming the win",
    "goodbye": "Trident has to leave / shut down mid-conversation",
    "chat_reply": "the opponent wrote something in the chat and Trident answers them directly. "
                  "It must make sense as a reply to almost anything: greetings, jokes, trash talk, "
                  "questions about chess, comments about the game, short one-word messages",
    "reply_gl": "the opponent wished Trident good luck",
    "reply_gg": "the opponent said good game",
    "reply_hi": "the opponent said hello",
    "reply_ty": "the opponent thanked Trident",
    "reply_stockfish": "the opponent revealed they are Stockfish or another engine. Trident raises "
                       "its trident and shouts the motto",
}

# Style nudge per category, on top of the shared persona.
STYLE = {
    "chat_reply": "Make each line a complete, self-contained reply that works for almost any "
                  "message. Vary the intent: playful, smug, kind, ominous, puzzled, philosophical, "
                  "a question back, a short 'Blub'. Never repeat a theme.",
    "reply_stockfish": "Every single line MUST contain the exact words SPEAR THE FISH and Blub.",
    "losing": "Gracious and cheerful in defeat, never bitter, never insulting.",
    "win": "Pleased but kind, never gloating cruelly.",
    "draw_offer": "Trident is considering the draw offer; it may decline politely or tease.",
}


def _load_env() -> None:
    """Pick up the bot's .env without overriding real environment variables."""
    path = ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class Budget:
    """Keep the request rate under the free tier (default 30/min) across all workers."""

    def __init__(self, per_minute: int):
        self.per_minute = max(1, per_minute)
        self.lock = threading.Lock()
        self.sent: List[float] = []

    def wait(self) -> None:
        while True:
            with self.lock:
                now = time.monotonic()
                self.sent = [t for t in self.sent if now - t < 60.0]
                if len(self.sent) < self.per_minute:
                    self.sent.append(now)
                    return
                delay = 60.0 - (now - self.sent[0]) + 0.05
            time.sleep(max(0.05, delay))


class Client:
    def __init__(self, key: str, model: str, budget: Budget):
        import requests
        self.requests = requests
        self.key, self.model, self.budget = key, model, budget

    def complete(self, system: str, user: str, max_tokens: int = 2200,
                 attempts: int = 6) -> str:
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": user}],
                "temperature": 1.0, "top_p": 0.95, "max_tokens": max_tokens}
        headers = {"Authorization": f"Bearer {self.key}", "Accept": "application/json"}
        for attempt in range(1, attempts + 1):
            self.budget.wait()
            try:
                r = self.requests.post(NVIDIA_URL, json=body, headers=headers, timeout=120)
                if r.status_code == 429:
                    raise RuntimeError("rate limited")
                r.raise_for_status()
                data = r.json()
                return data["choices"][0]["message"]["content"] or ""
            except Exception as e:                       # noqa: BLE001 - retry everything
                if attempt == attempts:
                    raise
                wait = min(60.0, 2.0 ** attempt) + random.uniform(0, 1.5)
                print(f"    retry {attempt}/{attempts - 1} after {e} ({wait:.0f}s)", flush=True)
                time.sleep(wait)
        return ""


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")

# Extra words the model sometimes slips in: not on Lichess's list, but off-character for Trident.
UNSAFE = re.compile(
    r"\b(kill|kills|killed|killing|murder|murdered|die|dies|died|dead|death|suicide|rape|raped|"
    r"sex|sexual|nazi|hitler|slave|slavery|terrorist|bomb|bombed|shoot|shot|gun|guns|"
    r"god|jesus|christ|allah|buddha|quran|bible|religion|politics|political|president|election)\b",
    re.I,
)


def parse(raw: str) -> List[str]:
    """Lines from a model answer: strip fences, numbering, bullets, quotes and emoji."""
    text = str(raw or "")
    text = re.sub(r"```[a-zA-Z]*", "", text)
    out: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line)
        line = line.strip().strip('"“”\'').strip()
        line = EMOJI.sub("", line).strip()
        # normalise the placeholder spellings a model tends to use
        for name in PLACEHOLDERS:
            line = re.sub(r"[\[(<]\s*%s\s*[\]>)]" % name, "{%s}" % name, line, flags=re.I)
        line = re.sub(r"\{\{\s*(\w+)\s*\}\}", r"{\1}", line)
        line = re.sub(r"\s{2,}", " ", line)
        if line:
            out.append(line)
    return out


def acceptable(line: str, allow: Set[str], must: Set[str], never: Set[str]) -> Optional[str]:
    """Why the line is unusable, or None when it is good."""
    if len(line) < 8:
        return "too short"
    try:
        fields = {f for _, f, _, _ in string.Formatter().parse(line) if f}
    except ValueError:
        return "bad braces"
    if not fields <= set(PLACEHOLDERS):
        return f"unknown placeholder {fields - set(PLACEHOLDERS)}"
    if not fields <= allow:
        return f"placeholder not usable here {fields - allow}"
    if must and not all(m in line.lower() for m in must):
        return "missing required words"
    if never & fields:
        return "placeholder not allowed"
    try:
        filled = line.format(**SAMPLE)
    except (KeyError, IndexError, ValueError):
        return "cannot fill"
    if len(filled) > 140:
        return "too long"
    if not is_clean(filled):
        return f"flagged {flagged(filled)}"
    if UNSAFE.search(filled):
        return f"off-character ({UNSAFE.search(filled).group(0)})"
    lowered = filled.lower()
    if "http" in lowered or "www." in lowered or "lichess.org" in lowered:
        return "link"
    if "{" in filled or "}" in lowered:
        return "stray brace"
    if line.lower() in {"spear the fish", "spear the fish!", "blub", "blub."}:
        return "too plain"
    return None


def prompt_for(category: str, count: int) -> tuple:
    when = WHEN.get(category, category.replace("_", " "))
    allow = PLAN[category][1]
    must = PLAN[category][2]
    examples = CURATED.get(category, [])[:6]
    placeholders = ", ".join("{%s}" % p for p in sorted(allow)) or "none"
    rules = [
        f"Write {count} NEW lines for the category '{category}'.",
        f"This category fires when {when}.",
        f"Placeholders available (use them literally, only if they fit): {placeholders}.",
        "If a placeholder is not available, do not use any braces at all.",
        "One line per line of output. No numbering, no bullets, no quotes, no emoji, no links,",
        "no markdown, no commentary before or after. At most 140 characters per line.",
        "Each line must work on its own and be clearly different from the others.",
    ]
    if must:
        rules.append("Every line must contain: " + ", ".join(sorted(must)) + ".")
    if category in STYLE:
        rules.append(STYLE[category])
    if examples:
        rules.append("Match this voice and format (these are examples, do not copy them):")
        rules.extend("  " + e for e in examples)
    system = (PERSONA + " You are now writing a large pre-recorded line bank offline, so the bot can "
              "answer instantly during games. Follow the format rules exactly.")
    return system, "\n".join(rules)


def save_bank(path: Path, lines: Dict[str, List[str]], model: str) -> None:
    data = {"version": 1, "model": model,
            "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "lines": {c: v for c, v in lines.items() if v}}
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(Path(path))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="", help="comma-separated categories")
    ap.add_argument("--target-scale", type=float, default=1.0,
                    help="multiply every target (2 = twice as many lines)")
    ap.add_argument("--per-request", type=int, default=40)
    ap.add_argument("--per-minute", type=int, default=30)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default=str(BANK_FILE))
    ap.add_argument("--audit", action="store_true",
                    help="re-check the recorded bank and drop anything that fails, then exit")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    _load_env()
    key = os.environ.get("NVIDIA_API_KEY", "")
    model = os.environ.get("NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")

    out = Path(args.out)
    existing = load_bank(out)
    for category in existing:
        existing[category] = list(existing[category])
    categories = [c for c in PLAN if not args.only or c in set(args.only.split(","))]

    if args.audit:
        seen: Set[str] = set()
        dropped: Dict[str, int] = {}
        kept: Dict[str, List[str]] = {}
        for category, lines in existing.items():
            allow, must, never = PLAN[category][1], PLAN[category][2], PLAN[category][3]
            for line in lines:
                why = "duplicate" if line in seen else acceptable(line, allow, must, never)
                if why:
                    dropped[why] = dropped.get(why, 0) + 1
                    continue
                seen.add(line)
                kept.setdefault(category, []).append(line)
        for category in existing:
            if category not in kept:
                kept[category] = []
        total_before = sum(len(v) for v in existing.values())
        total_after = sum(len(v) for v in kept.values())
        existing = kept
        save_bank(out, existing, model)
        print(f"audit: {total_before} -> {total_after} lines, dropped {total_before - total_after}: {dropped}")
        return 0

    if not key:
        print("NVIDIA_API_KEY is not set (env or .env)", file=sys.stderr)
        return 2

    targets = {c: max(len(CURATED[c]), int(round(PLAN[c][0] * args.target_scale))) for c in categories}
    total_target = sum(targets.values())
    print(f"plan: {len(categories)} categories, {total_target} lines, "
          f"{sum(len(v) for v in existing.values())} already recorded", flush=True)
    if args.dry_run:
        for c in categories:
            print(f"  {c:16} {len(existing.get(c, [])):4} / {targets[c]}")
        return 0

    client = Client(key, model, Budget(args.per_minute))
    stop = threading.Event()
    lock = threading.Lock()

    def save() -> None:
        with lock:
            save_bank(out, existing, model)

    def generate(category: str) -> None:
        allow, must, never = PLAN[category][1], PLAN[category][2], PLAN[category][3]
        target = targets[category]
        global_seen = {line for lines in existing.values() for line in lines}
        local_seen = set(existing.get(category, []))
        rejections: Dict[str, int] = {}
        barren = 0
        while not stop.is_set():
            with lock:
                have = len(existing.get(category, []))
            if have >= target:
                break
            want = min(args.per_request, target - have + 6)
            system, user = prompt_for(category, want)
            try:
                raw = client.complete(system, user)
            except Exception as e:                        # noqa: BLE001
                print(f"  {category}: giving up this round: {e}", flush=True)
                break
            added = 0
            for line in parse(raw):
                if len(existing.get(category, [])) >= target:
                    break
                if line in local_seen or line in global_seen:
                    rejections["duplicate"] = rejections.get("duplicate", 0) + 1
                    continue
                why = acceptable(line, allow, must, never)
                if why:
                    rejections[why] = rejections.get(why, 0) + 1
                    continue
                with lock:
                    existing.setdefault(category, []).append(line)
                local_seen.add(line)
                global_seen.add(line)
                added += 1
            if added:
                save()
                barren = 0
            else:
                barren += 1
                if barren >= 5:
                    print(f"  {category}: no progress after {barren} rounds, moving on", flush=True)
                    break
                time.sleep(1.0)
            if not raw.strip():
                break
        with lock:
            print(f"  {category:16} {len(existing.get(category, [])):4} / {target}"
                  + (f"   dropped: {rejections}" if rejections else ""), flush=True)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            list(pool.map(generate, categories))
    except KeyboardInterrupt:
        stop.set()
    save()

    total = sum(len(v) for v in existing.values())
    print(f"done: {total} lines in {out}")
    for c in categories:
        if len(existing.get(c, [])) < targets[c]:
            print(f"  short: {c} {len(existing.get(c, []))}/{targets[c]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Would Lichess flag this chat line? Checked the way lila's chat analyser (Analyser.scala) does it:
lower-case, "/" removed, look-alike characters mapped to letters (@ -> a, 0 -> o, ...), then the
English word list with its automatic plurals, and the critical list. Plus a few words Trident's
kind persona never uses anyway, and no links (Lichess drops bot chat lines that contain links).
Needs Python 3.11+ (the lists use possessive quantifiers such as "++").
"""

from __future__ import annotations

import re
from typing import List

from .lichess_words import CRITICAL, EN


def _words(block: str) -> List[str]:
    return [w for w in block.splitlines() if w.strip()]


def _grouped(words: List[str]) -> str:
    # lila: words.mkString("(", "|", ")").replace("(", "(?:") - every group non-capturing
    return ("(" + "|".join(words) + ")").replace("(", "(?:")


# English words also match their plurals: "s*" after a final e, "[aeiou]?s*" otherwise.
_EN_RE = re.compile(r"(?i)\b" + _grouped([w + ("s*+" if w.endswith("e") else "[aeiou]?s*+") for w in _words(EN)]) + r"\b")
_CRITICAL_RE = re.compile(r"(?i)\b" + _grouped(_words(CRITICAL)) + r"s?\b")

_LATINIFY = str.maketrans({"@": "a", "$": "s", "0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t",
                           "9": "g", "е": "e", "а": "a", "ı": "i", "у": "y", "х": "x", "к": "k", "Н": "h",
                           "о": "o"})

_LINK = re.compile(r"(?i)(https?://|www\.|\b[a-z0-9-]+\.(com|org|net|io|gg|tv|me|co|xyz|app|dev|ly)\b)")
_HARSH = re.compile(r"(?i)\b(damn\w*|dammit|crap\w*|hell|suck\w*|shut\s*up|kill\w*|die|dies|dying|dead|"
                    r"death|drown\w*|ugly|fat|useless|worthless|stfu)\b")


def _prepare(text: str) -> str:
    lower = str(text)[:2000].lower().replace("/", "")
    lower = "".join(c for c in lower if not 768 <= ord(c) <= 879)        # combining accents
    return lower.translate(_LATINIFY)


def flagged(text: str) -> List[str]:
    """The words Lichess's analyser would flag in this text (empty: none)."""
    found = [m.group(0) for m in _EN_RE.finditer(_prepare(text))]
    found += [m.group(0) for m in _CRITICAL_RE.finditer(str(text).lower().translate(_LATINIFY))]
    return found


def has_link(text: str) -> bool:
    return bool(_LINK.search(text or ""))


def is_clean(text: str) -> bool:
    """Safe to send: nothing Lichess flags, nothing harsh, no links."""
    return bool(text) and not flagged(text) and not has_link(text) and not _HARSH.search(text)

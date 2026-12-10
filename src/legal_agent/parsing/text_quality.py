"""The unknown-token share for the parsing comparison (ticket 18, stories 53-54).

The share of word tokens of three or more letters that are not in the fixed word list. It needs no
model: a clean sentence scores near 0, and the publisher's OCR noise ("t!ie", "Enginee1ing", "Si11g")
scores high. The list is `wordlist.txt`, beside this module, and `scripts/build_parsing_wordlist.py`
made it. The name does not reuse the glossary's *Text quality*, which is `ocr` or `born_digital`.
"""

from __future__ import annotations

import re
import string
from functools import lru_cache
from pathlib import Path

WORDLIST_PATH = Path(__file__).with_name("wordlist.txt")
MIN_LETTERS = 3

_TOKEN = re.compile(r"\S+")
_ALPHA_PART = re.compile(r"[^\W\d_]+")  # runs of letters, with no digits or punctuation
_EDGE = string.punctuation + "“”‘’–—"


def _tokens(text: str) -> list[str]:
    """Word tokens of three or more letters, with edge punctuation removed."""
    found: list[str] = []
    for raw in _TOKEN.findall(text):
        token = raw.strip(_EDGE).lower()
        if sum(char.isalpha() for char in token) >= MIN_LETTERS:
            found.append(token)
    return found


def _known(token: str, lexicon: frozenset[str]) -> bool:
    if token in lexicon:
        return True
    parts = _ALPHA_PART.findall(token)
    return len(parts) > 1 and all(len(part) >= MIN_LETTERS and part in lexicon for part in parts)


def unknown_token_share(text: str, lexicon: frozenset[str] | set[str]) -> float:
    """The share of word tokens of 3+ letters that the word list does not hold."""
    tokens = _tokens(text)
    if not tokens:
        return 0.0
    words = lexicon if isinstance(lexicon, frozenset) else frozenset(lexicon)
    return sum(not _known(token, words) for token in tokens) / len(tokens)


@lru_cache(maxsize=1)
def load_lexicon(path: Path = WORDLIST_PATH) -> frozenset[str]:
    """The committed word list: one lowercase word per line, blank lines and `#` comments skipped."""
    words = {
        line.strip().lower()
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    return frozenset(words)

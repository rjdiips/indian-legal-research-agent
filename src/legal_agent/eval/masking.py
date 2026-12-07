"""Citation masking: turn one numbered paragraph into a retrieval query (spec stories 12-18).

Pure: paragraph text, the Citation spans in it and the Gold Judgments' party names and citation
strings go in; the query or the reason to drop the case comes out. No database.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from indian_sc_judgments_mcp.citations.extract import norm_party
from indian_sc_judgments_mcp.citations.short_names import is_generic

MARKER = "[CITATION]"
MIN_WORDS = 25
MASKER_VERSION = "1"

# Between two markers: only spaces, punctuation and "and" (a Parallel citation or a list of cases).
_JOINER = re.compile(r"(?:[\s:=;,]|\band\b)*", re.I)


@dataclass(frozen=True)
class Gold:
    """What the query must not give away: Gold Judgments' party names and citation strings."""

    names: tuple[str, ...] = field(default_factory=tuple)
    citations: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Masked:
    query: str


@dataclass(frozen=True)
class Dropped:
    reason: str  # leak_name | leak_citation | too_short


def mask(text: str, spans: Iterable[tuple[int, int]], gold: Gold) -> Masked | Dropped:
    query = _replace(text, spans)
    if _leaks_name(query, gold.names):
        return Dropped("leak_name")
    if _leaks_citation(query, gold.citations):
        return Dropped("leak_citation")
    if len(query.replace(MARKER, " ").split()) < MIN_WORDS:
        return Dropped("too_short")
    return Masked(query)


def _replace(text: str, spans: Iterable[tuple[int, int]]) -> str:
    out: list[str] = []
    pos = 0
    last_end: int | None = None  # end of the previous span, while only joiners lie since it
    for start, end in sorted(spans):
        if last_end is not None and start >= last_end and _JOINER.fullmatch(text[last_end:start]):
            last_end = max(last_end, end)  # merge: drop the joiner text, keep one marker
            pos = last_end
            continue
        if start < pos:  # overlapping span: extend the marker already written
            pos = max(pos, end)
            last_end = pos
            continue
        out.append(text[pos:start])
        out.append(MARKER)
        pos = last_end = end
    out.append(text[pos:])
    return "".join(out)


def _leaks_name(query: str, names: Iterable[str]) -> bool:
    words = norm_party(query)
    for name in names:
        wanted = norm_party(name)
        if not wanted or is_generic(name):
            continue
        n = len(wanted)
        if any(words[i : i + n] == wanted for i in range(len(words) - n + 1)):
            return True
    return False


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _leaks_citation(query: str, citations: Iterable[str]) -> bool:
    flat = _squash(query)
    return any(c and _squash(c) in flat for c in citations)

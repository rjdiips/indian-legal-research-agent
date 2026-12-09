"""Citation masking: turn one paragraph or body window into a retrieval query (spec stories 12-18).

Pure: the text, the Citation spans in it, the Gold Judgments' party names and citation strings and the
party words that are distinctive enough to leak go in; the query or the reason to drop the case comes
out. No database.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from indian_sc_judgments_mcp.citations.extract import norm_party
from indian_sc_judgments_mcp.citations.short_names import is_generic

MARKER = "[CITATION]"
MIN_WORDS = 25
MASKER_VERSION = "2"

# A distinctive word of a party name names the case on its own (verification 1, fix 3). It needs at
# least 4 letters, and it must be rare. On 2026-12-09, the 19,034 such words in the full-corpus chunks
# had document frequencies with median 35, p75 145 and p90 819. A limit of 200 dropped 3,514 of the
# 110,771 cases that would otherwise be kept (3.17%), and all 20 drops read by stable hash were real
# leaks. With the other drop reasons, 3,535 cases carry it. A larger limit drops more cases with no
# measured gain. The limit is a document frequency, not a share, so it stays fixed as the corpus
# grows.
DISTINCTIVE_MIN_LETTERS = 4
MAX_DISTINCTIVE_DOCUMENTS = 200

# Between two markers: only spaces, punctuation and "and" (a Parallel citation or a list of cases).
_JOINER = re.compile(r"(?:[\s:=;,]|\band\b)*", re.I)


@dataclass(frozen=True)
class Gold:
    """What the query must not give away: Gold Judgments' party names and citation strings, and the
    distinctive words of those names (lowercase, as `norm_party` gives them)."""

    names: tuple[str, ...] = field(default_factory=tuple)
    citations: tuple[str, ...] = field(default_factory=tuple)
    distinctive: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Masked:
    query: str


@dataclass(frozen=True)
class Dropped:
    reason: str  # leak_name | leak_citation | too_short
    detail: str | None = None  # "word" when the distinctive-word part of leak_name dropped it


def distinctive_words(
    names: Iterable[str],
    document_frequency: Mapping[str, int],
    *,
    max_documents: int = MAX_DISTINCTIVE_DOCUMENTS,
) -> tuple[str, ...]:
    """The party-name words that name a case on their own: at least 4 letters, in few chunks, and not
    part of a Generic party, which is shared by too many cases to name one."""
    found: set[str] = set()
    for name in names:
        if not name or is_generic(name):
            continue
        for word in norm_party(name):
            if len(word) >= DISTINCTIVE_MIN_LETTERS and document_frequency.get(word, 0) <= max_documents:
                found.add(word)
    return tuple(sorted(found))


def mask(text: str, spans: Iterable[tuple[int, int]], gold: Gold) -> Masked | Dropped:
    query = _replace(text, spans)
    if _leaks_name(query, gold.names):
        return Dropped("leak_name")
    if _leaks_word(query, gold.distinctive):
        return Dropped("leak_name", "word")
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


def _leaks_word(query: str, words: Iterable[str]) -> bool:
    """A distinctive party word as a whole word, in any case: `Burmah`, not `Burbank`."""
    return any(re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", query, re.I) for word in words)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _leaks_citation(query: str, citations: Iterable[str]) -> bool:
    flat = _squash(query)
    return any(c and _squash(c) in flat for c in citations)

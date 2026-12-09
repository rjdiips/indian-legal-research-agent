"""Citation masking: turn one paragraph or body window into a retrieval query (spec stories 12-18).

Pure: the text, the Citation spans in it, the Gold Judgments' party names and citation strings, the
party words that are distinctive enough to leak, and the party words that may not sit next to a
marker go in; the query or the reason to drop the case comes out. `judgment_start` also finds where
the judgment proper starts in an unnumbered Judgment, so window cases can leave out the editor's
headnote, "referred to" lists and counsel. No database.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from indian_sc_judgments_mcp.citations.extract import norm_party
from indian_sc_judgments_mcp.citations.short_names import is_generic

MARKER = "[CITATION]"
MIN_WORDS = 25
MASKER_VERSION = "3"

# A distinctive word of a party name names the case on its own (verification 1, fix 3). It needs at
# least 4 letters, and it must be rare. On 2026-12-09, the 19,034 such words in the full-corpus chunks
# had document frequencies with median 35, p75 145 and p90 819. A limit of 200 dropped 3,514 of the
# 110,771 cases that would otherwise be kept (3.17%), and all 20 drops read by stable hash were real
# leaks. With the other drop reasons, 3,535 cases carry it. A larger limit drops more cases with no
# measured gain. The limit is a document frequency, not a share, so it stays fixed as the corpus
# grows.
DISTINCTIVE_MIN_LETTERS = 4
MAX_DISTINCTIVE_DOCUMENTS = 200

# A Gold party word can name its case next to a marker even when it is too common to name the case
# alone: "Burmah [CITATION] cases", "[CITATION], Salem" (verification 1b). The word is matched only
# within a few words before or after a marker, so a topic word far from a case name does not drop a
# case. On 2026-12-09, applying this to the 107,257 cases ticket 20 kept dropped 4,146; a stable-hash
# read of 20 found 19 real leaks (the other was "M/s. [CITATION] Enterprises" in a property table,
# a party word next to a marker but not naming the case). No read case needed a lower limit. The
# limit is a document frequency, so it stays fixed as the corpus grows.
MAX_NEAR_MARKER_DOCUMENTS = 3000
NEAR_MARKER_WORDS = 6

# The line where the judgment proper starts, i.e. where the editor's headnote, "referred to" lists
# and counsel end, in a Judgment with no numbered paragraphs. Only whole lines count: a phrase
# quoted inside the headnote is not the start. The patterns are written from the cleaned texts of
# 24 Judgments across the decades 1950-2010; OCR variants such as "delive'eed", "pelivered" and
# "J udgme,nt oi" are matched where they were common.
_START_COURT = r"(?:cou\w{0,3}|c\w{1,4}rt)"
_START_DELIVERED = r"[dp]elive\w*(?:['’]\w*)?"
_START_WAS = r"wa\W{0,2}s"
_START_OF = r"o[fi]"
_START_DELIVERY = (
    re.compile(
        rf"(?:The\s+)?judg\w{{0,5}}ment\s+{_START_OF}\s+the\s+{_START_COURT}\s+{_START_WAS}\s+{_START_DELIVERED}",
        re.I,
    ),
    re.compile(
        rf"(?:The\s+)?judg\w{{0,5}}ment\s+{_START_OF}\s+.{{1,80}}?\b{_START_WAS}\s+{_START_DELIVERED}",
        re.I,
    ),
    re.compile(rf"(?:The\s+Court\s+)?{_START_DELIVERED}\s+the\s+following\s+judg", re.I),
    re.compile(
        rf"(?:The\s+)?(?:following\s+)?(?:judg\w+|order)\s+{_START_OF}\s+the\s+{_START_COURT}"
        rf"\s+{_START_WAS}\s+{_START_DELIVERED}",
        re.I,
    ),
)
_START_ALONE = re.compile(r"^\W*(?:JUDGMENT|JUDGEMENT)\W*$", re.I)
# "<NAME>, J.-", "<NAME> J.:", "<NAME>, C.J.-" opening the judgment. Not a party name followed by
# more party words ("Soli J. Sorabjee") and not a panel list in brackets.
_START_JUDGE = re.compile(r"^\W*[A-Z][A-Z.'\- ]{2,50},\s*J\.\s*[-–—:.]\s*[A-Z]")
# The delivery phrase starts the line or a sentence in it, not just any phrase inside prose.
_STARTS_A_LINE = re.compile(r"(?:^|[.!?;:])[\s·,;:\-–—\"'”’)]*$")

# Between two markers: only spaces, punctuation and "and" (a Parallel citation or a list of cases).
_JOINER = re.compile(r"(?:[\s:=;,]|\band\b)*", re.I)
# Words for the near-marker check: each marker stays one token, so it is never counted as a word.
_NEAR_TOKEN = re.compile(r"\[CITATION\]|[a-z0-9]+", re.I)


@dataclass(frozen=True)
class Gold:
    """What the query must not give away: Gold Judgments' party names and citation strings, the
    distinctive words of those names (lowercase, as `norm_party` gives them), and the party words
    that may not sit next to a marker."""

    names: tuple[str, ...] = field(default_factory=tuple)
    citations: tuple[str, ...] = field(default_factory=tuple)
    distinctive: tuple[str, ...] = field(default_factory=tuple)
    near_marker: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Masked:
    query: str


@dataclass(frozen=True)
class Dropped:
    reason: str  # leak_name | leak_citation | too_short
    detail: str | None = None  # "word" or "near_marker" for the part of leak_name that dropped it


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


def near_marker_words(
    names: Iterable[str],
    document_frequency: Mapping[str, int],
    *,
    max_documents: int = MAX_NEAR_MARKER_DOCUMENTS,
) -> tuple[str, ...]:
    """The Gold party words that may not sit within `NEAR_MARKER_WORDS` of a marker: the same
    letters and Generic rule as `distinctive_words`, with a larger document-frequency limit."""
    return distinctive_words(names, document_frequency, max_documents=max_documents)


def may_leak(query: str, names: Iterable[str], *, min_letters: int = DISTINCTIVE_MIN_LETTERS) -> bool:
    """A Gold party word that masking left in the query, whatever its document frequency (ticket 16).

    The masker drops a case when such a word names its case on its own or sits next to a marker. A
    word that is too common for both rules can still be a leak, for example a place word or a whole
    common name. The evaluation flags those cases instead of dropping more of them.
    """
    words = {
        word
        for name in names
        if name and not is_generic(name)
        for word in norm_party(name)
        if len(word) >= min_letters
    }
    return _leaks_word(query, words)


def judgment_start(text: str) -> int | None:
    """The offset where the judgment proper starts in a cleaned text with no numbered paragraphs, or
    None when no start line is found (then every window is kept). A whole line must match one of the
    delivery or judge-name patterns; a phrase quoted in the headnote does not."""
    offset = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        if _START_ALONE.match(body):
            return offset
        for pattern in _START_DELIVERY:
            match = pattern.search(body)
            if (
                match
                and _STARTS_A_LINE.search(body[: match.start()])
                and not _quoted_before(body, match.start())
            ):
                return offset
        if _START_JUDGE.match(body):
            return offset
        offset += len(line)
    return None


def _quoted_before(line: str, pos: int) -> bool:
    depth = 0
    for char in line[:pos]:
        if char in ('"', "“"):
            depth += 1
        elif char == "”":
            depth = max(0, depth - 1)
    return depth % 2 == 1


def mask(text: str, spans: Iterable[tuple[int, int]], gold: Gold) -> Masked | Dropped:
    query = _replace(text, spans)
    if _leaks_name(query, gold.names):
        return Dropped("leak_name")
    if _leaks_word(query, gold.distinctive):
        return Dropped("leak_name", "word")
    if _leaks_near_marker(query, gold.near_marker):
        return Dropped("leak_name", "near_marker")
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


def _leaks_near_marker(query: str, words: Iterable[str]) -> bool:
    """A Gold party word as a whole word, in any case, within `NEAR_MARKER_WORDS` words of a marker.
    Markers and the word itself do not count as the intervening words."""
    wanted = set(words)
    if not wanted:
        return False
    tokens = [token.lower() for token in _NEAR_TOKEN.findall(query)]
    markers = [i for i, token in enumerate(tokens) if token == MARKER.lower()]
    if not markers:
        return False
    return any(
        token in wanted and any(abs(i - marker) - 1 <= NEAR_MARKER_WORDS for marker in markers)
        for i, token in enumerate(tokens)
    )


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def _leaks_citation(query: str, citations: Iterable[str]) -> bool:
    flat = _squash(query)
    return any(c and _squash(c) in flat for c in citations)

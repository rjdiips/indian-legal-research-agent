"""Citation string extraction (Day 3): the pure parsing core.

`parse_judgment` takes one Judgment's cleaned text, Opinions and paragraphs and returns its
Citations, each with its place (Opinion, Pinpoint paragraph, offsets) and Citation category. It
uses no database. The reporter forms are ported from the data gate's `legal_rules.py`; `_FORMS`
keeps the gate's order, because the first form to claim a span wins. Case names ("X v. Y") are
Citations too, and each citation string carries the case name written before it (`name_before`).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from indian_sc_judgments_mcp.corpus.parse import Opinion, Paragraph

# Building blocks, verbatim from the gate except `SUP`, which also reads `SUPP.`.
Y = r"[12][0-9IlOS]{3}"  # year; OCR digits repaired by _fix
OB = r"[\[\(\{\|]\s*"
CB = r"\s*[\]\)\}\|jJlI1]"
V = r"(?:\d{1,3}|[IilL]{1,3}|[Il1][O0])"  # volume; OCR I/l for 1
SC_R = r"[Ss]\s?\.?\s?[CcOo0]\s?\.?\s?[Rr]\.?"
LEAD = r"(?<!\d)(?:\d{1,3}(?=(?:19|20)\d\d\b))?"
PG = r"(\d{1,4}|I)\b"
MG = r"(?:[A-H]\s){0,2}"  # margin letters between parts
SUP = r"[Ss][Uu][Pp][a-zA-Z]*\.?"
P = r"(\d{1,4})\b"

_YEAR = re.compile(r"(?:19|20)\d\d$|18\d\d$")


@dataclass(frozen=True)
class Citation:
    raw: str  # text[start:end], as written
    start: int  # offsets into the cleaned text
    end: int
    opinion: int
    paragraph: int | None  # Pinpoint number; None outside a numbered paragraph
    category: str  # supreme_court | high_court | foreign | unknown
    reporter: str | None  # SCR, INSC, ...; None for a case name
    canon: str | None  # the normalised string: `[2013] 6 SCR 453`, `2022 INSC 853`
    year: int | None
    supp: bool
    volume: int | None
    page: int | None
    case_name: str | None = None  # as written: the name itself, or the name before a string


@dataclass(frozen=True)
class Parsed:
    citations: list[Citation]


@dataclass(frozen=True)
class _Parts:
    reporter: str
    canon: str
    year: int | None
    supp: bool = False
    volume: int | None = None
    page: int | None = None


def _fix(s: str) -> str:
    """OCR letters for digits in a year or volume."""
    return s.translate(str.maketrans("IliLOS", "111105"))


def _insc(g: tuple) -> _Parts:
    y, n = _fix(g[0]), int(g[1])
    return _Parts("INSC", f"{y} INSC {n}", int(y), page=n)


def _scr(g: tuple) -> _Parts | None:
    y, vol, supp, page = _fix(g[0]), g[1] or g[3], bool(g[2]), 1 if g[4] == "I" else int(g[4])
    vol = _fix(vol) if vol else None
    if not _YEAR.match(y) or (vol and len(vol) > 2):
        return None
    volume = int(vol) if vol else None
    canon = f"[{y}] {'Supp. ' if supp else ''}{f'{volume} ' if volume else ''}SCR {page}"
    return _Parts("SCR", canon, int(y), supp, volume, page)


def _scr_glued(g: tuple) -> _Parts | None:
    """`[196112 S.C.R. 537`: OCR read `]` as `1` and glued it to the volume."""
    y, vol, page = _fix(g[0]), _fix(g[1]), int(g[2])
    if len(vol) > 2:
        return None
    return _Parts("SCR", f"[{y}] {int(vol)} SCR {page}", int(y), volume=int(vol), page=page)


_FORMS: list[tuple[re.Pattern[str], Callable[[tuple], _Parts | None]]] = [
    (re.compile(rf"\b({Y})\s+INSC\s+{P}"), _insc),
    (
        re.compile(
            rf"{LEAD}(?:{OB})?({Y})(?:{CB})?\s*{MG}(?:\(?({V})\)?\s*)?({SUP}\s*)?(?:\(?({V})\)?\s*)?{SC_R}\s*{MG}{PG}"
        ),
        _scr,
    ),
    (re.compile(rf"(?:{OB})({Y})({V})\s*{SC_R}\s*{P}"), _scr_glued),
]

_SUPREME_COURT = {"SCR", "INSC"}


def _category(parts: _Parts) -> str:
    return "supreme_court" if parts.reporter in _SUPREME_COURT else "unknown"


# Case names: a run of capitalised words (with joining words) on each side of `v.` or `versus`.
# Words do not cross a line break, but the separator may (`JOSEPH SHINE v.\nUNION OF INDIA`).
_WORD = r"(?:[A-Z][A-Za-z.&'/-]*|\([A-Z]\))"
_JOIN = r"(?:of|and|&|the|for|by|through|alias)"
_PARTY = rf"(?:{_WORD}[ \t]+(?:(?:{_WORD}|{_JOIN})[ \t]+){{0,8}})?{_WORD}"
_NAME = re.compile(rf"\b{_PARTY}\s+(?:[vV][sS]?\.|[vV][sS]\b|[vV]ersus|VERSUS)\s+{_PARTY}")
_LEAD_IN = re.compile(r"^(?:(?:In|See|Cf\.|Also|Case Law Cited)\s+)+")

# Ported from the data gate (`legal_rules.py`): party normalisation and the name before a string.
_ABBR = [(r"\bu\s?\.?\s?o\s?\.?\s?i\b\.?", "union of india"), (r"\bu\.\s?p\.", "uttar pradesh"),
         (r"\bup\b", "uttar pradesh"), (r"\bm\.\s?p\.", "madhya pradesh"), (r"\bmp\b", "madhya pradesh"),
         (r"\ba\.\s?p\.", "andhra pradesh"), (r"\bap\b", "andhra pradesh"),
         (r"\bh\.\s?p\.", "himachal pradesh"), (r"\bt\.\s?n\.", "tamil nadu"),
         (r"\bw\.\s?b\.", "west bengal"), (r"\bj\s?&\s?k\b", "jammu kashmir"),
         (r"\bmaharastra\b", "maharashtra"),
         (r"\bcit\b", "commissioner income tax"), (r"\bc\.i\.t\.", "commissioner income tax"),
         (r"\bcto\b", "commercial tax officer")]  # fmt: skip
# The gate's list plus `corp`: metadata writes "ANTRIX CORP. LTD." for "Antrix Corporation Limited".
_STOP = set(
    re.findall(
        r"\w+",
        """the of and or an a in at by for ors others anr another etc ltd limited pvt private co company corp
        corporation corpn m s ms mr shri sri smt dr appellant respondent petitioner lrs thr through vs v""",
    )
)
_SEPARATOR = re.compile(r"\s+(?:[vV][sS]?\.?|[vV]ersus|VERSUS)\s+")
_NAME_BEFORE = re.compile(
    r"([A-Z][^;:\[\]\(\)]{1,110}?)\s+(?:v\.|vs\.?|V\.|Vs\.?|versus|v)\s+([A-Z][^;:\[\]\(\)]{1,110}?)[\s,;]*[-–]?\s*$"
)
_LABEL = re.compile(
    r"^[\-–—\s]*(?:overruled|held not good law|held not correct law|held inapplicable|referred to|relied on"
    r"|relied upon|followed|distinguished|approved|affirmed|explained|considered|applied|dissented from)"
    r"[\s\.,;:]*",
    re.I,
)
# The gate's boundaries plus a spaced dash, which ends a headnote item (`182 - relied on. Tata ...`).
_BOUNDARY = re.compile(
    r"(?:;\s|\]\s|\s[-–—]\s|(?<=[a-z]{3})\.\s(?=[A-Z])|\.\s(?=[A-Z][a-z]+\s[a-z])"
    r"|\bin\s(?=[A-Z])|\bIn\s(?=[A-Z])|\bof\s(?=[A-Z][a-z]+\s+(?:v\.|vs))|\bsee\s|\bSee\s|\bunder\s"
    r"|\bfollowed\s|\band\s(?=[A-Z][^ ]* .{0,50} v\.))"
)


def norm_party(s: str) -> list[str]:
    """A party name as words, with abbreviations spelled out and common filler words removed."""
    s = unicodedata.normalize("NFKC", s or "").lower()
    for a, b in _ABBR:
        s = re.sub(a, b, s)
    s = re.sub(r"\b(and|&)\s+(ors?|others?|anr|another|etc)\b\.?", " ", s)
    return [w for w in re.findall(r"[a-z]+", s) if w not in _STOP and len(w) > 1]


def name_key(name: str) -> str | None:
    """`petitioner words v respondent words`, each side sorted; None unless both sides have words.
    Equal keys mean both parties match: `name` resolution compares these keys."""
    sides = _SEPARATOR.split(name, maxsplit=1)
    if len(sides) != 2:
        return None
    words = [sorted(set(norm_party(side))) for side in sides]
    return " v ".join(" ".join(w) for w in words) if all(words) else None


def name_before(text: str, start: int, floor: int = 0) -> str | None:
    """The case name written just before a citation string, never before `floor` (the end of the
    previous string). Ported from the gate, but returns the name as written."""
    lo = max(floor, start - 260)
    w = text[lo:start]
    for rx in (
        re.compile(r"^[\s,;:.\]\)]+(?:\([^)]{0,20}\))?[\s,;:.]*"),
        _LABEL,
        re.compile(r"^(?:\[?[A-Z0-9\-, ;]{0,14}\]?)\s*\.[\-\.\s]*(?=[A-Z])"),
    ):
        if m := rx.match(w):
            lo, w = lo + m.end(), w[m.end() :]
    w = re.sub(r"[\[\(]\s*$", "", w)
    # The gate tried only the text after the last boundary, but `. Union of` after `v` is one too.
    cuts = [m.end() for m in _BOUNDARY.finditer(w)][::-1] + [0]
    base, m = next(((lo + c, m) for c in cuts if (m := _NAME_BEFORE.search(w[c:]))), (lo, None))
    if not m or re.search(r",\s+[a-z]", m.group(2)):  # a clause follows the name: it is not "before"
        return None
    name = text[base + m.start(1) : base + m.end(2)].strip(" ,.")
    return re.sub(r"\s+reported\s+(?:as|in)$", "", _LEAD_IN.sub("", name)) or None


def _names(text: str, title: str | None, strings: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Spans of "X v. Y" case names, except names inside a citation string and the Judgment's own
    title, which the cause title and running titles write in capitals."""
    own = set(norm_party(title or "")) - {"versus", "state", "union", "india"}
    spans = []
    for m in _NAME.finditer(text):
        s = m.start() + _LEAD_IN.match(m.group()).end() if _LEAD_IN.match(m.group()) else m.start()
        raw = text[s : m.end()]
        if name_key(raw) is None or any(s < b and a < m.end() for a, b in strings):
            continue
        if _SEPARATOR.sub(" ", raw).isupper() and own & set(norm_party(raw)):
            continue
        spans.append((s, m.end()))
    return spans


def _containing(spans: list, offset: int):
    return next((s for s in spans if s.start <= offset < s.end), None)


def _floor(previous_end: int, paragraphs: list[Paragraph], start: int) -> int:
    """Where the name before a string may start: after the previous string, in the same paragraph."""
    para = _containing(paragraphs, start)
    return max(previous_end, para.start if para else 0)


def parse_judgment(
    text: str, opinions: list[Opinion], paragraphs: list[Paragraph], *, title: str | None = None
) -> Parsed:
    """`title` is the Judgment's own metadata title, so that its own name is not a Citation."""
    found: list[tuple[int, int, _Parts]] = []
    for rx, read in _FORMS:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < b and a < e for a, b, _ in found):
                continue
            if parts := read(m.groups()):
                found.append((s, e, parts))
    found.sort(key=lambda f: f[0])

    def place(s: int, e: int) -> dict:
        para, opinion = _containing(paragraphs, s), _containing(opinions, s)
        return dict(raw=text[s:e], start=s, end=e, opinion=opinion.number if opinion else 1,
                    paragraph=para.number if para else None)  # fmt: skip

    citations = [
        Citation(
            **place(s, e),
            category=_category(parts),
            reporter=parts.reporter,
            canon=parts.canon,
            year=parts.year,
            supp=parts.supp,
            volume=parts.volume,
            page=parts.page,
            case_name=name_before(text, s, floor=_floor(found[i - 1][1] if i else 0, paragraphs, s)),
        )
        for i, (s, e, parts) in enumerate(found)
    ]
    citations += [
        Citation(
            **place(s, e),
            category="unknown",
            reporter=None,
            canon=None,
            year=None,
            supp=False,
            volume=None,
            page=None,
            case_name=text[s:e],
        )  # fmt: skip
        for s, e in _names(text, title, [(s, e) for s, e, _ in found])
    ]
    return Parsed(sorted(citations, key=lambda c: c.start))
